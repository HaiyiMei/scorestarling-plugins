# Changing a score: edited copies, previews, marks and specific fixes

Read this when a change needs more than one `edit_score` operation, when
you add printed marks or reduce a part to one line, and for specific fixes. The live tool schema
lists every operation's fields and limits (in a chat app, so does
`get_workflow_guide(topic="operations")`).

## In place, always

Every change to an existing score stays in that score as its next revision, with its recording
comparison, open view, comments and undo history. Never make a new score to change one:
`create_score` and `transcribe_music` make separate scores without that history. Make a new score only when the user asks for one, such as an
arrangement ([arranging.md](arranging.md)) or another transcription.

## Operations: edit_score

`edit_score(score_id, revision, operation)` applies one operation at the exact current revision;
stale revisions and unknown note or mark IDs are refused. It takes effect at once and `undo`
reverts it. Read note IDs, staves, voices and marks with `get_score` (filter by `measure`,
`part_id` or `note_ids`), and re-read after each change: re-engraving, a new meter or bar lines,
scaling note values, rewriting the rhythm and re-beating replace note IDs.

Note, rhythm, voice and bar edits that belong together go in one batch,
`{"action": "batch", "operations": [...]}` with up to 30 of them (no undo, redo, marks or layout):
one version that one `undo` reverts, each operation made on what the one before left. A refusal
names the operation (`Operation N`) and saves none of them. A version for every step of a round
fills the history the user undoes through.

## A few bars: read_bars and write_bars

When exposed, these tools read and save up to 16 bars of one part directly, without downloading a
file. Read a coherent phrase and its context; request fewer bars if the result is too large.
Use compact ABC when it represents the edit, or `format=musicxml` for measure elements with
their IDs and the divisions, key, meter and clefs in force. Save the same selected bars, part
and revision with `write_bars`, giving either `abc` or `musicxml`. Keep the ABC header and voices,
or the existing MusicXML note IDs. Other bars stay in place; undo restores the change.
Inspect reported repitches and boundary ties, re-read the saved bars, and proof their pages.
The playback-basis and source-evidence checks below still apply to a compact bar edit.

With a mid-bar clef, `read_bars(format="abc")` can return "These bars could not be written as ABC".
Use `format="musicxml"` on MCP. Web Starling's bar tools use ABC only: use `copy_to_sandbox`,
edit the MusicXML with Python, then use `upload_link` and
`revise_score(sandbox_file_id=...)` at the original revision.

Cross-staff beams need a shared `<voice>`, explicit `<stem>up</stem>` below and
`<stem>down</stem>` above, and enough `staff_spacing` in `edit_score` `layout` (try 12 to 16).
Put a mid-bar `<attributes><clef>` inline immediately before the affected voice's note or chord.
Keep it out of cursor jumps made with `<forward>` or `<backup>` and break the beam at the clef.
See [refinement.md](refinement.md#engrave-piano-details-in-musicxml) for proofing and dense beats.

## An edited copy: revise_score

For a whole-file round, or notation the exposed bar tools cannot represent:

1. Call `export_score` with `format="editing_copy"` and the required `revision` for the whole round
   (the changes you are about to save or preview together). It is the score's MusicXML for your
   own edits: it works on every opened score and is saved back into the same score, so it is not
   a download for the user. Never present it as one or link it as a file; when the user asks for
   a MusicXML file, that is a download ([delivery.md](delivery.md)), which follows the account.
   In a chat app, fetching it can make the chat ask the user first ([chat-hosts.md](chat-hosts.md)
   step 6).
2. Make every change in that copy, keeping each note's `id` attribute.
3. Save it once with `revise_score` (the file as an attachment, or the text as `musicxml`),
   giving the revision it was exported from. `preview=true` saves it as a suggestion the user
   applies or discards instead.
4. Re-read IDs with `get_score`, `review_score` the result, and say in plain words what changed.
   If `revise_score` refuses, it says what differs: fix the file and save again.

How the copy plays back depends on `document_model.playback_basis`: legacy performance-backed
notes retain their bound timing; score-based playback follows the edited notation. A changed
pitch plays at the new pitch; a removed note stops sounding; a note without an existing `id`
is added where it is written. Verify exported onsets/releases after rhythm or grace changes
before promising preservation; keeping an ID is not that verification.
Parts stay the same. Without the exported IDs, only notation changes that keep every pitch are
accepted.

One export serves one save. When notation-only fixes and proposed note changes both need the
copy, save the notation-only fixes first, then export the new revision for the preview.

If you cannot fetch or edit the file, check the bounded bar tools before declaring a gap. Use
operations for what they express (`fill_rest`, `delete_notes`, `set_pitch`, or a batch), and
report only the corrections no available editing route can complete as unsupported.

## Requests and proposals

- Requested corrections within the stated goal save undoable versions, including removals the
  request covers (tidying the hands can drop doubled and stray notes). Results identify the
  changes, including removed notes; undo restores the previous version. Host tool, file and
  network approvals still apply. Requested arrangements are separate scores beside the original.
- Which changes you propose rather than make, and how a proposal reaches the user, is the
  host's call ("What a change needs" in [SKILL.md](../SKILL.md)). A preview holds one as a
  suggestion: `revise_score` with `preview=true`, or, where the host has it, `preview_score_edit`
  (one operation, or a batch of them as one suggestion; every action except undo and redo).
  Explain its scope, `review_score` the preview, and say what improves and what gets worse. A
  preview changes nothing until the user accepts it; the user applies or discards it where the
  score is shown. In a chat app, the panel's requests and applying a preview are in
  [chat-hosts.md](chat-hosts.md) step 6.
- Up to five previews can wait on one revision, but applying one makes the others stale: put
  related changes into one preview.
- On a stale revision, re-read `get_score` and reconsider the proposal against the new score
  rather than repeating it silently.
- A request to review is not permission to delete plausible voices.

## Printed marks

Printed marks are objects of their own, as in a notation program: tempo and expression words
(rit., a tempo), rehearsal marks (A, A6), metronome marks, dynamics, hairpins and fermatas, each
with an ID in `get_score` `marks`. Use `add_mark`, `update_mark`, `move_mark` and `delete_mark`
when the user asks for a mark, or when one text is doing two jobs, instead of rewriting the
score. To extend an 8va, use `move_mark` with its `mark_id` and the last covered `end_note_id`.
Check the written span and sounding pitches first, then look at the saved span. A mark can
report the right endpoint while the printed line ends on a different note.

Example: a section "A6" where the music returns to tempo is two marks on the same note, printed
stacked, never one text "A6 · a tempo":
`{"action":"add_mark","kind":"rehearsal","note_id":"n…","text":"A6"}` and
`{"action":"add_mark","kind":"words","note_id":"n…","text":"a tempo"}`. An ABC `"^A6"` arrives
as words; `update_mark` with `kind: "rehearsal"` makes it the boxed section label.

For score-based documents (`document_model.playback_basis: score`), metronome marks, dynamics,
hairpins and fermatas affect current-score playback and exports. Words and rehearsal marks are silent.
For legacy documents, only dynamics change playback; a metronome mark is printed only and playback
keeps the historical performance's tempo. Jianpu exports carry the same marks.

## One note at a time

When the user explicitly asks for a one-note-at-a-time melody, `reengrave` with `line: "single"`
keeps one note at a time on one staff and removes the other notes from playback too (undo brings
them back), without transcribing again. It is a reduction of the music, not a way of showing it.
A part still named after the piano becomes Melody. It suits a single-part recording only.

- Merely naming a voice, a violin or a flute does not authorize removing real simultaneous
  notes, and a `single_line` suggestion is `voices: 1`, not this.
- Apply an already requested reduction with `edit_score`; one the user did not ask for is a
  proposal ("Requests and proposals").
- The user can do the same in Score settings › Rewrite from the recording, which also offers one
  staff with chords, two piano staves and the shortest note. Other simplifications are arrangements
  ([arranging.md](arranging.md)).

## Page layout

`edit_score` with `{"action":"layout", ...}` lays out the pages as notation programs do. Only the
pages, the PDF and the score view change: notes, note IDs and playback stay, and undo restores the
previous layout. Fields left out keep their values; `null` puts one back to its default, and
`reset: true` puts all back.

| Field | Does |
| --- | --- |
| `bars_per_system` | Bars on every line, 1–32. A line or page break restarts the count |
| `system_breaks` | Bars (as printed, e.g. `["9"]`) that start a new line |
| `page_breaks` | Bars that start a new page; pages between them still fill by themselves |
| `staff_size` | Staff size in percent of the default, 50–150. 85–90 often saves a page; below 70 gets hard to read |
| `staff_spacing`, `system_spacing` | Room between the staves of a line, and between lines (0–48, default 8) |

- Read first: the `get_score` overview's `layout` lists each page's lines (`[{"page":1,"systems":["1-3","4-6"]}]`)
  and `settings.page_layout` the choices in force.
- Keep more room for dense bars and those with pedal, lyrics or other marks. Start a new system
  before a crowded passage. Choose page breaks at playable turns and judge the space at the bottom
  after rendering. Use `system_spacing` to distribute the lines when a page has room.
- Check the printed page at the intended paper size. Keep the staff readable when fitting fewer pages.
  Review the densest system before accepting the new layout.
- The renderer reads no `<print>`, `<scaling>` or `<system-layout>` from the MusicXML; line and page
  breaks written into an edited copy are taken over, nothing else. `reengrave` writes the notes again
  from the recording (rhythm spelling and IDs can change): it is not a layout tool. No export to
  MuseScore is needed for layout.

## Specific fixes

**Pitch and octave.** Use real selected note IDs with `transpose` or `set_pitch`. Distinguish
written from sounding pitch for transposing instruments. When the user names only a letter
("should be an E"), take the nearest note of that name and say the exact pitch you wrote (E5,
E♭5) so they can correct it; ask only when the key leaves it truly unclear.

**Meter, pickup and beat level.**
- Inspect the current settings first. Preview `set_meter` (one time signature for the whole
  score) or `rebar_pickup` with a confirmed pickup length in quarter-note beats; `rebar_pickup`
  moves every bar line. `set_pickup` only marks a first bar that is already partial.
- Never infer a pickup length from an underfull bar alone. A solo-piano score's pickup was
  estimated from the playing: change it with clear source evidence, and ask only when the
  downbeat stays unclear.
- For a passage-only change of beat unit, `write_bars` can keep the existing measure IDs and count:
  for example, a 4/4 bar of eight eighths at quarter = 150 can be written as 2/4 with eight
  sixteenths at quarter = 75 (two beamed groups of four). Both bars last 1.6 seconds. Include
  the following boundary measure to restore the original meter, divisions and tempo there.
  Scale the other voices, rests and tied durations proportionally, retaining their IDs. Check
  actual seconds before and after. This is an editorial choice where the source and the user's
  requested grouping already settle the pulse; asking whether to merge bars is unnecessary.
- Notes that look halved or doubled may mean the beat level is off. A slow ballad whose
  sixteenths came out as eighths under a doubled tempo mark needs `scale_note_values` with
  `factor` 0.5 (halve every value); a quick waltz written in sixteenths at half its tempo needs
  2 (double). Establish the beat level from complete phrases and their returns first, then
  preview it. The tempo mark changes with the values; a solo-piano score finds its time signature
  and bar lines again. Check the meter and first downbeat against the source, and verify exported
  playback for the current playback basis rather than assuming the playing stayed unchanged.
- A 6/8 song written as 3/4 (the same bar length) only needs `set_meter`.

**A different pulse.** `rewrite_rhythm` changes a steady recording's note values and bar lines
together at an explicit quarter-note `bpm`, `beats` and `beat_type`, without inference or
credits. It keeps the played notes, controls, pitch bends and comparison playback, with MIDI
rounding below 0.1 ms. Check its availability in the review and the source evidence: tracked or
changing tempo, pickups, imported sheet music, and marks or tuplets it cannot keep are refused.
Do not apply an uncalibrated candidate merely because it ranks first; preview new
interpretations and re-read IDs afterwards.

**A wrong tracked beat.** A solo-piano score follows the beat the Piano engine tracked, and
`rewrite_rhythm` refuses it. When that beat is wrong (a swung piece read as 3/4 at 150 where it
swings in 4/4 at about 130, a tempo off by 4:3, bars starting off the beat), `rebeat` writes it
again: `bpm` (quarter notes), `beats`, `beat_type`, `downbeat` (the second a bar starts: the
start of the note there, from `get_score`) and, for swing, `swing` (the share of each beat its
first eighth takes; 2/3 for a triplet feel), so long-short pairs print as even eighths. The beats
follow the playing from that downbeat, so a player's drift is kept and the printed tempo is what
they played; notes before it make a pickup. Every note keeps its time and hand. Choose the
downbeat where the returning phrase starts, apply it, then read the score again: the phrases
should now start at the same place in their bars.

**Quantized rhythm.** Compare onsets, durations and the supplied tempo. `set_duration` corrects
a supported note length but changes playback note-offs, so it is not notation-only cleanup;
`rebeam` changes grouping only; `reengrave` with `grid: "8th"` rewrites the whole performance on
a coarser grid. When a timing repair is unsupported, explain it rather than inventing an
operation or starting another transcription without the user's authorization.

**A shifted passage.** When a passage came in a beat or two late or early while what comes before
is right, `shift_time {measure, onset?, quarters, part_id?, staff?}` (or `note_id` in place of
`measure` and `onset`) moves everything struck from that point on later (`quarters` +) or earlier
(−), with its ties, slurs, grace notes and marks: one call, never note by note. `onset` counts
quarter-note beats from the bar's start. Later opens rests at the point (a note held over it holds
on) and adds bars at the end; earlier removes the beats just before the point, cutting a note held
into them, and drops end bars it leaves empty. Leave out `part_id` for every part; `staff` moves
one hand. A point inside a tuplet is refused: start from its first note. Preview it when you
propose it yourself, since it changes how the music reads. `rebar_pickup` would move every bar
line instead.

**Hands and staves.** `set_staff {note_ids, staff, clef?}` moves played notes of a part on two
staves to the other hand's staff (1 upper, right hand; 2 lower, left hand), as one notation edit:
every note keeps its ID, pitch, start and length, so the playing and the IDs you hold stay valid.
"Give the accompaniment to the left hand" is one call with the accompaniment's IDs (read them from
`get_score`; a chord can move in part, a tied note moves with its whole tie, a tuplet moves whole).
For a passage over many bars, name where the notes are instead of listing IDs:
`select {measures: "1-28", voice?, below?, above?, part_id?}` takes the other staff's sounding
notes in those bars, only in that voice and strictly below or above those MIDI pitches when given
(C5 = 72). Read one bar with `get_score` first to see which voice the accompaniment is in, or which
pitch separates it from the melody; the preview or the result's count shows what moved.
Rests under the moved notes are covered, rests are written where a hand is left empty, and voices,
stems and beams are set again in the bars touched. Leave `clef` out unless the user names a clef:
`auto`, the default, gives the receiving hand the treble or bass clef its notes read in wherever it
then holds one line (it was resting, or the moved notes continue its own), and the old clef returns
after them. An accompaniment from middle C up, such as K. 545's, reads in the treble clef, as
Mozart wrote it; a low one keeps the bass clef. `keep` leaves clefs alone, `treble` or `bass` sets
one. It is refused for a part on one staff and for a slur or tuplet it would split (select the whole
phrase). Preview it when the user asked to look first. Never repitch or delete notes to imitate a
staff move. For a video, watch the bars first (`review_score` with `check=watch`): each frame lists the notes struck there with
their ID and staff, so a note in the other hand can be moved by its ID.

**Guitar TAB.** TAB is a setting of the score, not a second score: `set_tablature {part_id?, view,
tuning?, capo?, strings?}` shows a guitar, bass or ukulele part with TAB under the staff (`both`),
as TAB alone (`tab`) or not (`off`), and the score view, PDF, parts and MusicXML follow; the notes and
playback never change. Pass the tuning the user names (a preset such as `drop_d` or `dadgad`, or
the open strings from the lowest, `["D2","A2","D3","G3","B3","E4"]`) and the capo fret; a Pro part
already starts from the tuning its supplier's TAB named. `strings: "lowest"` (the default) writes
each note at its lowest fret, as notation apps do; `"hand"` keeps the hand in one position when
the user asks for fewer shifts or an easier fingering. For one note, `set_string {note_ids, string}`
plays it on another string at the same pitch (string 1 is the top line, high e; `null` returns it
to the rule) and `set_fret {note_ids, string, fret}` writes a fret, which changes the pitch to the
one that fret plays. `get_score` lists each note's `string` and `fret`; `tab_issue` marks a note no
string can play as written (below the lowest string, above the top fret, or more notes at once than
strings), and validation lists those bars: tell the user rather than moving notes on your own. When
the user wants TAB in the conversation, `export_score` `tab_text` (with `part_id` for one part)
returns plain-text TAB to paste; for Guitar Pro, TuxGuitar or Songsterr, `guitar_pro` is a .gp5 file
of every part with the TAB parts on the strings shown, their tuning and capo (on accounts with existing
download access).

Re-engraving operations (`reengrave`, `rebeat`, `scale_note_values`) write the
notation again from the playing. Printed words, rehearsal and metronome marks, dynamics, hairpins
and fermatas go with the played notes they stand on and keep their IDs (one between notes goes to
the nearest played note); chord symbols and tuplets still block them. `rewrite_rhythm` refuses
printed marks.

**Voices, beams, stems and rests.** `set_voice {note_ids, voice}` moves notes to voice 1–4 of
their staff, keeping their place, length and pitch (with two voices, 1 stems up and 2 down):
chord tones leave their chord, tie chains go whole, a grace note goes with the note it leads
into, rests make room, and an equal-length note already there takes them into its chord. Beams
join notes of one voice, so `set_voice` first. `set_tie` also ties notes in different voices of a
staff into one held sound. `set_beam {note_ids, beam: join|break|none|auto}` (a join takes in the
beams the notes are already in), `set_stem {note_ids, stem: up|down|flip|auto}`, and
`set_visibility {note_ids | measures, staff?, visible}` hides or shows rests: a hidden rest is
not listed, so show hidden rests by bar. On a score that still plays its recording's
performance, `set_voice`, `set_beam`, `set_stem`, `set_visibility`, `shift_time` and a batch make
it play from its notation from that version on; the recording stays for comparison.

**Ties, slurs and tuplets** are operations (`set_tie`, `set_slur`, `create_tuplet`,
`remove_tuplet`). Never flatten genuine tuplets.

**Swing, grace notes, arpeggios and pedal.** Write them in the edited MusicXML copy.

**Notes not bound to the playing.** Inspect validation and the note mapping before editing
playback. `repair_bindings` repairs only unambiguous links. Do not guess MIDI bindings or align
audio precisely from `notation_estimate` times. MusicXML and PDF may still export; MIDI and
audio need complete bindings. Report what stays unresolved, in plain words ("some notes can't be
edited one by one yet").

## What no operation does

Nothing edits the played onsets and offsets freely or the local tempo map. A global voice cap or
rhythm grid cannot replace local editing, and duration edits have chord, binding and rhythm
restrictions. Report a gap in plain words without inventing action names or destructive
workarounds.

## Another transcription of the same recording

When a recording was transcribed as the wrong instrument ("it's a piano"), and the user agrees,
call `transcribe_music` with the score's `score_id` and the right `provider`: it makes a new score from
the same recording, the first score stays, and nothing is uploaded again. Follow its job like an
upload; a band still needs its price question. Never use it merely to fix notation. Sheet music
and notation imports have no recording to transcribe again.

## Rebuilding music from ABC

Rewriting a passage or a whole score as ABC and calling `create_score` makes a new score. Use it
only when the user wants a new score (an arrangement) or the first reading is unusable, not to
correct a transcription you can edit in place.

- Keep the original draft, and say that the result is a new score.
- Compare every pitch and rhythm change between the new and the old score against the source,
  with the bars before and after. For a draft read from a PDF or an image, check against
  enlarged original pages: clef, key, staff position, accidentals, grace notes and ties.
- Check that the coverage and the markings survived; a rewrite is a new reconstruction, not
  proof that every detail of the source came through.
- A valid structure, or a model calling the result corrected, does not prove fidelity. Until the
  changes are checked, report the remaining uncertainty rather than complete accuracy.
