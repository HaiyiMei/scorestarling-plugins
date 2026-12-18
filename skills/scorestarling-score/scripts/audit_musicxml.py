"""Read-only notation audit and attack-ID comparison for uncompressed MusicXML; no musical verdict."""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from zipfile import BadZipFile, ZipFile

MAX_BYTES = 16 * 1024 * 1024


def examples(items):
    return {'count': len(items), 'examples': items[:8]}


def read(path):
    with Path(path).open('rb') as source:
        data = source.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError('Use a non-empty, uncompressed MusicXML file no larger than 16 MiB')
    # External MusicXML DTDs are not fetched; refuse internal entity expansion.
    if b'<!ENTITY' in data.upper():
        raise ValueError('Remove entity declarations before this offline audit')
    root = ET.fromstring(data)
    for element in root.iter():
        element.tag = element.tag.rsplit('}', 1)[-1]
    if root.tag != 'score-partwise':
        raise ValueError('Expected uncompressed score-partwise MusicXML')
    return root


def check_beam(note, voice, staff, grace, active, warnings, location):
    # The primary beam defines the group. Secondary hooks do not start or end it.
    beam = next((beam.text for beam in note.findall('beam') if beam.get('number', '1') == '1'), None)
    lane = (voice, grace)
    if beam == 'begin':
        active[lane] = ([], [])
    if beam not in ('begin', 'continue', 'end') or lane not in active:
        return
    notes, clefs = active[lane]
    notes.append((staff, note))
    if beam != 'end':
        return
    del active[lane]
    staves = {staff for staff, _ in notes}
    missing = [note.get('id') for _, note in notes if not note.findtext('stem', '').strip()]
    if len(staves) > 1 and missing:
        warnings.append({
            **location, 'kind': 'cross_staff_beam_without_stem', 'voice': voice,
            'staves': sorted(staves), 'note_ids': missing[:8],
        })
    for at, staff in clefs:
        if staff in staves:
            warnings.append({
                **location, 'kind': 'mid_bar_clef_issue', 'reason': 'unbroken_beam',
                'staff': staff, 'voice': voice, 'beat_offset': str(at),
            })


def rendered_beams(root, path):
    """Match the pitched heads and measures first, then compare only chord leaders."""
    def members(node, name):
        return (e for e in node.iter() if name in e.get('class', '').split())

    notes = root.findall('part/measure/note')
    leaders = {n.get('id') for n in notes if n.find('chord') is None}
    expected = Counter(n.get('id') for n in notes if n.find('pitch') is not None)
    bars = Counter(m.get('id') for m in root.findall('part/measure'))
    drawn, measures, beams = Counter(), Counter(), Counter()
    if len(root.findall('part')) != 1:
        raise ValueError('Page comparison needs a single piano part')
    with ZipFile(path) as archive:
        pages = [f for f in archive.infolist() if f.filename.endswith('.svg')]
        for page in pages:
            with archive.open(page) as stream:
                data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES or b'<!ENTITY' in data.upper():
                raise ValueError('Use SVG pages up to 16 MiB without entity declarations')
            svg = ET.fromstring(data)
            measures.update(e.get('id') for e in members(svg, 'measure'))
            drawn.update(e.get('id') for e in members(svg, 'note'))
            for beam in members(svg, 'beam'):
                ids = frozenset(e.get('id') for e in members(beam, 'note')) & leaders
                strokes = len(beam.findall('.//{*}polygon'))
                if strokes:
                    beams[ids] += strokes
    if (not pages or None in expected or None in bars or measures != bars or drawn != expected
            or any(count != 1 for count in (*expected.values(), *bars.values()))):
        raise ValueError('Page IDs differ or are missing. Export both files from the same revision.')
    return len(pages), beams


def check_pulse(notes, drawn, counts, findings, location):
    """Inspect contiguous short onsets in a single staff and voice, within each quarter."""
    runs = []
    end = None
    for at, duration, note in sorted(notes, key=lambda row: row[0]):
        if note.find('pitch') is None or not 0 < duration < 1:
            continue
        if note.find('time-modification') is not None or at + duration > int(at) + 1:
            counts['skipped_short_onsets'] += 1
            continue
        if at != end or at == int(at):
            runs.append((int(at) + 1, []))
        runs[-1][1].append(note)
        end = at + duration
    for beat, run in runs:
        if len(run) == 1:
            counts['isolated_short_onsets'] += 1
            continue
        counts['pulse_groups'] += 1
        ids = [n.get('id') for n in run]
        problems = []
        marks = [next((b.text for b in n.findall('beam') if b.get('number', '1') == '1'), None) for n in run]
        if marks != ['begin'] + ['continue'] * (len(run) - 2) + ['end']:
            problems.append('primary_xml')
        strokes = drawn[frozenset(ids)] if drawn is not None else None
        if strokes == 0:
            problems.append('primary_page')
        types = [n.findtext('type') for n in run]
        if set(types) <= {'eighth', '16th'} and types.count('16th') >= 2:
            short = [i for i, value in enumerate(types) if value == '16th']
            if short[-1] - short[0] + 1 == len(short):
                secondary = [run[i].findtext("beam[@number='2']") for i in short]
                if secondary != ['begin'] + ['continue'] * (len(short) - 2) + ['end']:
                    problems.append('secondary_xml')
                if strokes == 1:
                    problems.append('secondary_page')
            else:
                problems.append('review_hooks')
        if problems:
            findings.append({**location, 'beat': beat, 'ids': ids, 'review': problems})


def pitch_value(pitch):
    step = pitch.findtext('step')
    semitone = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}[step]
    return 12 * (int(pitch.findtext('octave')) + 1) + semitone + Fraction(pitch.findtext('alter', '0'))


def pitch_name(pitch):
    alter = Fraction(pitch.findtext('alter', '0'))
    sign = {-2: 'bb', -1: 'b', 0: '', 1: '#', 2: '##'}.get(alter, f'({alter})')
    return pitch.findtext('step') + sign + pitch.findtext('octave')


def chord_gaps(location, tones):
    """Three consecutive attacks in one lane. Exclude rests, continuations and a handoff."""
    lanes, held = defaultdict(lambda: defaultdict(list)), defaultdict(list)
    for at, duration, staff, voice, note, value, tied in tones:
        held[value].append((at, at + duration))
        if not tied:
            lanes[staff, voice][at].append((value, at + duration, note))
    for (staff, voice), groups in lanes.items():
        times = sorted(groups)
        for left, at, right in zip(times, times[1:], times[2:]):
            if right - left > 2:
                continue
            before, middle, after = groups[left], groups[at], groups[right]
            if len(before) < 2 or len(before) != len(after) or len(before) != len(middle) + 1:
                continue
            if any(end != at for _, end, _ in before) or any(end != right for _, end, _ in middle):
                continue
            full = {p: n for p, _, n in before}
            inside = {p for p, _, _ in middle}
            if (len(full) != len(before) or full.keys() != {p for p, _, _ in after}
                    or len(inside) != len(middle) or not inside < full.keys()):
                continue
            missing, = full.keys() - inside
            if any(start <= at < end for start, end in held[missing]):
                continue
            yield {
                **location, 'staff': staff, 'voice': voice, 'beat_offset': str(at),
                'neighbors': [str(left), str(right)],
                'missing': pitch_name(full[missing].find('pitch')),
                'neighbor_chord': [pitch_name(full[p].find('pitch')) for p in sorted(full)],
                'note_ids': [note.get('id') for _, _, note in middle],
            }


def spelling_runs(rows):
    """A recurring contradiction of the signature is a place to listen for a cadence.

    Count bars rather than repeated notes. Never derive a tonic, mode or change point
    from accidentals. Separate staves with different signatures and stop at each change.
    """
    for (part, staff, start, fifths), bars in rows.items():
        if abs(fifths) > 7:
            continue
        order = 'FCGDAEB' if fifths >= 0 else 'BEADGCF'
        for step in order:
            written = (1 if fifths > 0 else -1) if step in order[:abs(fifths)] else 0
            for alter in (-1, 0, 1):
                if alter == written:
                    continue
                run = []
                for position, (index, number, pitches) in enumerate(bars):
                    votes = pitches[step, alter]
                    if not votes or pitches[step, written]:
                        continue
                    # Four bars in a six-bar phrase, not a flourish or one borrowed chord.
                    if run and index - run[-1][0] > 2:
                        run = []
                    run.append((index, number, position))
                    if len(run) < 4 or index - run[-4][0] > 5:
                        continue
                    a = run[-4][2]
                    if sum(p[step, written] for _, _, p in bars[a:position + 1]) > 1:
                        continue
                    yield {
                        'part': part, 'staff': staff, 'signature_from': start, 'fifths': fifths,
                        'sample_bars': [n for _, n, _ in run[-4:]], 'step': step,
                        'signature_alter': written, 'recurring_alter': alter,
                    }
                    break


def inspect(path, pages=None):
    root = read(path)
    counts = Counter()
    pulse_findings = []
    drawn = None
    if pages is not None:
        counts['pages'], drawn = rendered_beams(root, pages)
        counts['drawn_beams'] = len(drawn)
    unsafe, warnings, unbeamed, missing_ids = [], [], [], []
    attacks, ids = {}, set()
    gaps, signatures, spellings = [], [], defaultdict(list)
    for part in root.findall('part'):
        divisions = Fraction(1)
        simple = False
        keys = {}
        counts['parts'] += 1
        for index, measure in enumerate(part.findall('measure')):
            counts['part_measures'] += 1
            location = {'part': part.get('id'), 'measure': measure.get('number')}
            cursor, chord_at, boundary = Fraction(0), None, False
            lanes = defaultdict(list)
            tones, spell = [], defaultdict(Counter)
            active_beams = {}
            cursor_jump = False
            for element in measure:
                if element.tag == 'attributes':
                    for key in element.findall('key'):
                        staff = key.get('number')
                        if staff is None:
                            keys.clear()
                        fifths = key.findtext('fifths')
                        keys[staff] = (measure.get('number'), int(fifths) if fifths else None)
                        signatures.append({
                            **location, 'staff': staff or 'all', 'beat_offset': str(cursor),
                            'fifths': keys[staff][1], 'mode': key.findtext('mode'),
                        })
                    time = element.find('time')
                    if time is not None:
                        simple = (time.findtext('beats') in ('2', '3', '4') and time.findtext('beat-type') == '4'
                                  and len(time.findall('beats')) == 1)
                    divisions = Fraction(element.findtext('divisions', str(divisions)))
                    if divisions <= 0:
                        raise ValueError('MusicXML divisions must be positive')
                    clefs = element.findall('clef')
                    boundary |= bool(clefs)
                    for clef in clefs if cursor > 0 else ():
                        staff = clef.get('number', '1')
                        if cursor_jump:
                            warnings.append({
                                **location, 'kind': 'mid_bar_clef_issue', 'reason': 'cursor_jump',
                                'staff': staff, 'beat_offset': str(cursor),
                            })
                        for _, clef_positions in active_beams.values():
                            clef_positions.append((cursor, staff))
                elif element.tag == 'direction':
                    boundary |= element.find('direction-type/octave-shift') is not None
                elif element.tag in ('backup', 'forward'):
                    duration = Fraction(element.findtext('duration', '0')) / divisions
                    cursor += duration * (-1 if element.tag == 'backup' else 1)
                    chord_at, boundary = None, False
                    cursor_jump = True
                elif element.tag == 'note':
                    counts['noteheads'] += 1
                    ident = element.get('id')
                    if ident:
                        if ident in ids:
                            unsafe.append({**location, 'kind': 'duplicate_note_id', 'id': ident})
                        ids.add(ident)
                    grace = element.find('grace') is not None
                    chord = element.find('chord') is not None
                    duration = Fraction(element.findtext('duration', '0')) / divisions
                    if duration < 0 or (not grace and duration == 0):
                        unsafe.append({**location, 'kind': 'invalid_note_duration', 'id': ident})
                    if chord:
                        if chord_at is None:
                            unsafe.append({**location, 'kind': 'chord_without_base', 'id': ident})
                        if boundary:
                            unsafe.append({**location, 'kind': 'direction_inside_chord', 'id': ident})
                        at = chord_at
                    else:
                        at = cursor
                        chord_at, boundary = (at if element.find('rest') is None else None), False
                        if not grace:
                            cursor += duration
                    pitch = element.find('pitch')
                    voice, staff = element.findtext('voice', '1'), element.findtext('staff', '1')
                    cursor_jump = False
                    check_beam(element, voice, staff, grace, active_beams, warnings, location)
                    if pitch is not None and element.get('print-object') == 'no':
                        warnings.append({**location, 'kind': 'hidden_pitched_notes', 'id': ident})
                    if not grace and not chord:
                        lanes[(staff, voice)].append((at, duration, element))
                    counts['rests'] += element.find('rest') is not None
                    counts['rests_shorter_than_eighth'] += element.find('rest') is not None and duration < Fraction(
                        1, 2
                    )
                    counts['grace_notes'] += grace
                    counts['tie_starts'] += element.find('tie[@type="start"]') is not None
                    if pitch is None:
                        continue
                    value = pitch_value(pitch)
                    tied = (element.find('tie[@type="stop"]') is not None
                            or element.find('notations/tied[@type="stop"]') is not None)
                    if not grace and at is not None and duration > 0:
                        tones.append((at, duration, staff, voice, element, value, tied))
                        if not tied:
                            key_at, fifths = keys.get(staff, keys.get(None, (None, None)))
                            if fifths is not None:
                                spell[staff, key_at, fifths][pitch.findtext('step'), Fraction(pitch.findtext('alter', '0'))] += 1
                    if tied:
                        continue
                    counts['pitched_attacks'] += 1
                    if not ident:
                        missing_ids.append(location)
                        continue
                    attacks[ident] = {
                        'pitch': value,
                        'position': (part.get('id'), measure.get('number'), at),
                        'duration': duration,
                        'staff': staff,
                        'voice': voice,
                        'grace': grace,
                    }
            gaps.extend(chord_gaps(location, tones))
            for (staff, start, fifths), pitches in spell.items():
                spellings[part.get('id'), staff, start, fifths].append((index, measure.get('number'), pitches))
            if not simple:
                counts['skipped_pulse_measures'] += 1
            for (staff, voice), notes in lanes.items():
                if simple:
                    check_pulse(notes, drawn, counts, pulse_findings, {**location, 'staff': staff, 'voice': voice})
                run, end = [], None
                for at, duration, note in [*notes, (None, None, ET.Element('note'))]:
                    short = note.findtext('type') in ('16th', '32nd', '64th') and note.find('rest') is None
                    candidate = short and note.find('beam') is None
                    if run and (not candidate or at != end):
                        if len(run) > 1:
                            unbeamed.append(
                                {**location, 'staff': staff, 'voice': voice, 'notes': len(run), 'ids': run[:8]}
                            )
                        run = []
                    if candidate:
                        run.append(note.get('id'))
                    end = at + duration if at is not None else None
    return {
        'summary': dict(counts),
        'unsafe': examples(unsafe),
        'warnings': examples(warnings),
        'unbeamed_short_runs': examples(unbeamed),
        'pulse_beam_findings': examples(pulse_findings),
        'repeated_chord_leads': examples(gaps),
        'key_signatures': examples(signatures),
        'spelling_leads': examples(list(spelling_runs(spellings))),
        'attacks_without_ids': examples(missing_ids),
    }, attacks


def compare(before, after):
    retained = sorted(before.keys() & after.keys())
    result = {
        'retained_attack_ids': len(retained),
        'removed_attack_ids': examples(sorted(before.keys() - after.keys())),
        'added_attack_ids': examples(sorted(after.keys() - before.keys())),
    }
    for field in ('pitch', 'position', 'duration', 'staff', 'voice', 'grace'):
        result[field + '_changed'] = examples(
            [ident for ident in retained if before[ident][field] != after[ident][field]]
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('after', type=Path)
    parser.add_argument('--before', type=Path)
    parser.add_argument('--pages', type=Path, help='Starling pages ZIP for the same single-part revision')
    args = parser.parse_args()
    try:
        report, after = inspect(args.after, args.pages)
        result = {'after': report, 'performance_verified': False, 'source_accuracy_verified': False}
        if args.before:
            baseline, before = inspect(args.before)
            result.update(before=baseline, changes=compare(before, after))
        print(json.dumps(result, ensure_ascii=False))
        return 1 if report['unsafe']['count'] or (args.before and baseline['unsafe']['count']) else 0
    except (OSError, BadZipFile, ET.ParseError, ValueError, KeyError, TypeError, ZeroDivisionError) as error:
        print(json.dumps({'audit_completed': False, 'error': str(error)}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
