"""Synthetic notation audits catch write regressions without judging the recording or rewriting files."""
# size: medium

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'skills/scorestarling-score/scripts/audit_musicxml.py'
spec = importlib.util.spec_from_file_location('audit_musicxml', SCRIPT)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def score(notes, divisions=8):
    return f'<score-partwise><part id="P1"><measure number="1"><attributes><divisions>{divisions}</divisions></attributes>{notes}</measure></part></score-partwise>'


def note(ident, pitch='C', duration=2, extra=''):
    return f'<note id="{ident}">{extra}<pitch><step>{pitch}</step><octave>4</octave></pitch><duration>{duration}</duration><voice>1</voice><type>16th</type><staff>1</staff></note>'


class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def write(self, name, body):
        path = self.folder / name
        path.write_text(body)
        return path

    def test_chord_lead_finds_the_inner_note_at_a_fractional_offset_without_editing(self):
        def triad(prefix):
            return (note(prefix + 'c', 'C', 4) + note(prefix + 'e', 'E', 4, '<chord/>')
                    + note(prefix + 'g', 'G', 4, '<chord/>'))

        middle = note('dc', 'C') + note('dg', 'G', 2, '<chord/>')
        body = score(note('lead', 'F') + triad('a') + middle + triad('b'))
        path = self.write('chord.musicxml', body)
        report, _ = helper.inspect(path)
        self.assertEqual(report['repeated_chord_leads']['examples'], [{
            'part': 'P1', 'measure': '1', 'staff': '1', 'voice': '1', 'beat_offset': '3/4',
            'neighbors': ['1/4', '1'], 'missing': 'E4', 'neighbor_chord': ['C4', 'E4', 'G4'],
            'note_ids': ['dc', 'dg'],
        }])
        self.assertEqual(report['unsafe']['count'], 0)
        self.assertEqual(path.read_text(), body)
        for variant in (
            body.replace(middle, middle + note('de', 'E', 2, '<chord/>')),
            body.replace(middle, middle + '<forward><duration>2</duration></forward>'),
            body.replace(middle, middle.replace('<voice>1', '<voice>2')),
            body.replace(middle, middle.replace('<pitch>', '<tie type="stop"/><pitch>')),
            body.replace(triad('b'), triad('b').replace('<step>E', '<step>F')),
            # The same E is sustained across that beat in another voice or the other hand.
            *(body.replace('</measure>', '<backup><duration>12</duration></backup>'
                           + note('e', 'E', 12).replace('<voice>1', '<voice>2').replace('<staff>1', f'<staff>{s}')
                           + '</measure>') for s in (1, 2)),
        ):
            result, _ = helper.inspect(self.write('variant.musicxml', variant))
            self.assertEqual(result['repeated_chord_leads']['count'], 0, variant)

    def test_sustained_spelling_conflict_is_not_a_key_inference(self):
        def audit(change='', rest=''):
            bars = []
            for i in range(5):
                key = '<key><fifths>1</fifths><mode>major</mode></key>' if not i else change if i == 1 else ''
                bars.append(f'<measure number="{i}"><attributes><divisions>8</divisions>{key}</attributes>'
                            + note(str(i), 'F') + '</measure>')
            body = '<score-partwise><part id="P1">' + rest.join(bars) + '</part></score-partwise>'
            return helper.inspect(self.write('keys.musicxml', body))[0]

        report = audit()
        lead, = report['spelling_leads']['examples']
        self.assertEqual((lead['sample_bars'], lead['step'], lead['recurring_alter']), (['0', '1', '2', '3'], 'F', 0))
        self.assertNotIn('mode', lead)
        corrected = audit('<key><fifths>0</fifths><mode>minor</mode></key>')
        self.assertEqual(corrected['spelling_leads']['count'], 0)
        self.assertEqual(corrected['key_signatures']['examples'][-1]['mode'], 'minor')
        self.assertEqual(audit('<key number="2"><fifths>0</fifths></key>')['spelling_leads']['count'], 1)
        self.assertEqual(audit(rest='<measure number="R"><note><rest/><duration>8</duration></note></measure>')['spelling_leads']['count'], 0)

    def test_count_chord_onsets_by_beat_and_skip_compound_meter(self):
        pair = note('a', duration=4) + note('b', 'E', 4, '<chord/>') + note('c', duration=4)
        body = score(pair + note('d', duration=4)).replace('16th', 'eighth')
        body = body.replace('</attributes>', '<time><beats>3</beats><beat-type>4</beat-type></time></attributes>')
        report, _ = helper.inspect(self.write('chords.musicxml', body))
        self.assertEqual(report['summary']['pulse_groups'], 1)
        self.assertEqual(report['summary']['isolated_short_onsets'], 1)
        finding, = report['pulse_beam_findings']['examples']
        self.assertEqual(finding['ids'], ['a', 'c'])
        self.assertEqual(finding['review'], ['primary_xml'])
        compound = body.replace('3</beats>', '6</beats>').replace('4</beat-type>', '8</beat-type>')
        report, _ = helper.inspect(self.write('compound.musicxml', compound))
        self.assertEqual(report['summary']['skipped_pulse_measures'], 1)
        self.assertEqual(report['pulse_beam_findings']['count'], 0)

    def test_check_svg_strokes_and_reject_mismatched_page_ids(self):
        time = '<time><beats>3</beats><beat-type>4</beat-type></time>'
        notes = ''.join(note(n).replace('</note>', f'<beam number="1">{mark}</beam>'
                                        f'<beam number="2">{mark}</beam></note>')
                        for n, mark in [('a', 'begin'), ('b', 'end')])
        body = score(notes).replace('</attributes>', time + '</attributes>').replace('<measure ', '<measure id="m" ')
        path = self.write('score.musicxml', body)
        pages = self.folder / 'pages.zip'

        def check(strokes, last='b'):
            with ZipFile(pages, 'w') as archive:
                archive.writestr('score-1.svg', '<svg><g class="measure" id="m"><g class="beam">'
                                 f'{strokes}<g class="note" id="a"/><g class="note" id="{last}"/></g></g></svg>')
            report, _ = helper.inspect(path, pages)
            return report['pulse_beam_findings']['examples']

        self.assertEqual(check('')[0]['review'], ['primary_page'])
        self.assertEqual(check('<polygon/>')[0]['review'], ['secondary_page'])
        self.assertEqual(check('<polygon/><polygon/>'), [])
        with self.assertRaisesRegex(ValueError, 'Page IDs'):
            check('<polygon/>', 'wrong')

    def test_beaming_is_a_scoped_advisory_not_a_musical_verdict(self):
        body = score(''.join(note(f'n{i}') for i in range(4)))
        path = self.write('unbeamed.musicxml', body)
        report, _ = helper.inspect(path)
        self.assertEqual(report['unbeamed_short_runs']['examples'][0]['notes'], 4)
        self.assertEqual(report['unsafe']['count'], 0)
        tree = ET.fromstring(body)
        for i, n in enumerate(tree.findall('.//note')):
            ET.SubElement(n, 'beam', {'number': '1'}).text = 'begin' if i == 0 else 'end' if i == 3 else 'continue'
        beamed = self.write('beamed.musicxml', ET.tostring(tree, encoding='unicode'))
        self.assertEqual(helper.inspect(beamed)[0]['unbeamed_short_runs']['count'], 0)
        result = subprocess.run([sys.executable, str(SCRIPT), str(path)], check=False, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertFalse(json.loads(result.stdout)['performance_verified'])
        self.assertEqual(path.read_text(), body)

    def test_octave_and_clef_changes_cannot_split_a_chord(self):
        for direction in (
            '<direction><direction-type><octave-shift type="down" size="8"/></direction-type></direction>',
            '<attributes><clef><sign>G</sign><line>2</line></clef></attributes>',
        ):
            base, member = note('base'), note('member', 'E', extra='<chord/>')
            bad = self.write('bad.musicxml', score(base + direction + member))
            good = self.write('good.musicxml', score(base + member + direction))
            self.assertEqual(helper.inspect(bad)[0]['unsafe']['examples'][0]['kind'], 'direction_inside_chord')
            self.assertEqual(helper.inspect(good)[0]['unsafe']['count'], 0)

    def test_hidden_pitched_notes_are_nonfatal_and_keep_their_attacks(self):
        hidden = note('gliss').replace('<note ', '<note print-object="no" ')
        rest = hidden.replace('<pitch><step>C</step><octave>4</octave></pitch>', '<rest/>').replace(
            'id="gliss"', 'id="rest"'
        )
        path = self.write('hidden.musicxml', score(hidden + rest))
        report, attacks = helper.inspect(path)
        self.assertEqual(report['warnings']['examples'], [
            {'kind': 'hidden_pitched_notes', 'part': 'P1', 'measure': '1', 'id': 'gliss'},
        ])
        self.assertEqual(set(attacks), {'gliss'})
        result = subprocess.run([sys.executable, str(SCRIPT), str(path)], check=False, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)['after']['warnings']['count'], 1)

    def test_only_cross_staff_beams_warn_about_missing_stems(self):
        begin = note('upper').replace('</note>', '<stem>down</stem><beam number="1">begin</beam></note>')
        end = note('lower').replace('</note>', '<beam number="1">end</beam></note>')
        cross_staff = end.replace('<staff>1</staff>', '<staff>2</staff>')
        missing = self.write('missing.musicxml', score(begin + cross_staff))
        report, _ = helper.inspect(missing)
        self.assertEqual(report['warnings']['examples'][0]['kind'], 'cross_staff_beam_without_stem')
        self.assertEqual(report['warnings']['examples'][0]['note_ids'], ['lower'])
        self.assertEqual(report['warnings']['count'], 1)
        for label, last in (
            ('same_staff', end),
            ('with_stem', cross_staff.replace('<beam', '<stem>up</stem><beam')),
        ):
            good = self.write(label + '.musicxml', score(begin + last))
            self.assertEqual(helper.inspect(good)[0]['warnings']['count'], 0)

    def test_mid_bar_clef_warns_on_cursor_jumps_or_unbroken_beams(self):
        clef = '<attributes><clef><sign>G</sign><line>2</line></clef></attributes>'
        forward = '<forward><duration>2</duration></forward>'
        backup = '<backup><duration>2</duration></backup>'
        first, second = note('first', duration=4), note('second')
        beamed_first = first.replace('</note>', '<beam>begin</beam></note>')
        beamed_second = second.replace('</note>', '<beam>end</beam></note>')
        for label, body, reason in (
            ('forward', forward + clef + second, 'cursor_jump'),
            ('backup', first + backup + clef + second, 'cursor_jump'),
            ('beam', beamed_first + clef + beamed_second, 'unbroken_beam'),
        ):
            path = self.write(label + '.musicxml', score(body))
            warning = helper.inspect(path)[0]['warnings']
            self.assertEqual(warning['count'], 1)
            self.assertEqual(warning['examples'][0]['kind'], 'mid_bar_clef_issue')
            self.assertEqual(warning['examples'][0]['reason'], reason)
        for label, body in (
            ('inline', first + clef + second),
            ('bar_start', first + backup + backup + clef + second),
            ('other_staff', beamed_first + clef.replace('<clef>', '<clef number="2">') + beamed_second),
            ('split_beams', beamed_first + beamed_second + clef + note('third')),
        ):
            path = self.write(label + '.musicxml', score(body))
            self.assertEqual(helper.inspect(path)[0]['warnings']['count'], 0)

    def test_tie_heads_are_not_removed_attacks_and_resolution_is_inherited(self):
        body = score(
            note('held', duration=2) + note('tail', duration=2, extra='<tie type="stop"/>') + note('next', 'D')
        )
        before = self.write('before.musicxml', body)
        after = self.write('after.musicxml', score(note('held', duration=4) + note('next', 'D')))
        a, old = helper.inspect(before)
        _, new = helper.inspect(after)
        self.assertEqual(a['summary']['pitched_attacks'], 2)
        changes = helper.compare(old, new)
        self.assertEqual(changes['removed_attack_ids']['count'], 0)
        self.assertEqual(changes['pitch_changed']['count'], 0)
        self.assertEqual(changes['duration_changed']['examples'], ['held'])
        # The same written quarter at different divisions is not a duration change.
        one = helper.inspect(self.write('div4.musicxml', score(note('n', duration=4), divisions=4)))[1]
        two = helper.inspect(self.write('div8.musicxml', score(note('n', duration=8))))[1]
        self.assertEqual(helper.compare(one, two)['duration_changed']['count'], 0)

    def test_grace_conversion_retains_identity_and_repitch_is_reported(self):
        before = helper.inspect(self.write('before.musicxml', score(note('n'))))[1]
        grace = note('n', 'D', extra='<grace slash="yes"/>').replace('<duration>2</duration>', '')
        report, after = helper.inspect(self.write('after.musicxml', score(grace)))
        changes = helper.compare(before, after)
        self.assertEqual(report['summary']['grace_notes'], 1)
        self.assertEqual(changes['removed_attack_ids']['count'], 0)
        self.assertEqual(changes['pitch_changed']['examples'], ['n'])
        self.assertEqual(changes['grace_changed']['examples'], ['n'])

    def test_duplicate_ids_and_unsupported_input_fail_without_writes(self):
        duplicate = self.write('duplicate.musicxml', score(note('n') + note('n')))
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(duplicate)], check=False, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)['after']['unsafe']['count'], 1)
        for body in ('<!DOCTYPE score-partwise [<!ENTITY n "expanded">]>' + score(''), '<score-timewise/>'):
            path = self.write('refused.musicxml', body)
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(path)], check=False, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 2)
            self.assertFalse(json.loads(result.stderr)['audit_completed'])
            self.assertEqual(path.read_text(), body)

    def test_external_musicxml_doctype_needs_no_network(self):
        path = self.write(
            'external-dtd.musicxml',
            '<!DOCTYPE score-partwise SYSTEM "https://example.invalid/musicxml.dtd">' + score(note('n')),
        )
        report, attacks = helper.inspect(path)
        self.assertEqual(report['unsafe']['count'], 0)
        self.assertEqual(set(attacks), {'n'})


if __name__ == '__main__':
    unittest.main()
