# plan.json

One file per video, at the root of its project (`edits/<video>/plan.json`). `python3 -I tools/build_edit.py edits/<video>/plan.json` writes `index.html` from it. Change the plan, never the generated HTML. Start times are computed from the shot durations and snapped to the frame grid.

## Keys

| Key | Content |
| --- | --- |
| `title` | Name of the video, shown in HyperFrames |
| `format` | `landscape` (1920 × 1080) or `portrait` (1080 × 1920): sets sizes and positions of captions, cards and legends |
| `grade` | `{"look": "documentaire-v1", "adjust": {…}, "curves": {…}}`: the look of the profile laid over the primary correction measured for the session. `adjust` takes `exposure`, `contrast`, `whites`, `blacks`, `saturation`… |
| `shots` | Shots in order: `id`, `src` (`assets/selects/<rush>-<start>-<end>.mp4`), `in` (time inside the select), `dur`; optional `rate`, `ramp`, `zoom`, `crop` (horizontal centre, 0 to 1, for a 9:16 crop), `fit: "entier"` (keep a 16:9 frame whole inside 9:16), `audio: false`, `volume`, `duck`, and `note` (why this shot) |
| `voice` | Voice-over as an L-cut: `src`, `in`, `dur`, and `at_shot` (plus `offset`) or `at` |
| `cards` | Quote card: `text`, `dur`, `at_shot` or `at` |
| `legends` | Fixed corner legends: `corner` (`tl`, `tr`, `bl`, `br`) and `text` (`\n` for a new line) |
| `captions` | Word-for-word captions: `style` (`documentaire`), `words_dir` (absolute path to the word timestamps, one `<rush>.json` per rush), `fixes`, and `segments` that name a shot (`{"shot": "id"}`, the speech as cut) or give `rush`, `in`, `out`, `at` |
| `contexte` | What a stranger must know, and the shot that gives it: `{"phrase": "…", "plan": "<id>"}` |
| `faits` | Fact sheets checked by the lint: `["review/<block>/FAITS.md"]` |

## More keys

On a shot:

| Key | Effect |
| --- | --- |
| `move` | Very slow zoom or pull-back: `{"from": 1.0, "to": 1.06, "x": 0.5, "y": 0.45}` (scale at the first and last frame, around a fixed point) |
| `fondu` | Cross-dissolve from the previous shot, in seconds |
| `fade_in`, `fade_out`, `volume`, `duck` | Sound of the clip: fades, level, volume envelope `[[t, level], …]` |
| `voix_suite` | J-cut: this shot's sentence continues on the named shot |
| `window`, `sync` | Capsule layout: window 0, 1 or 2, and whether the shot starts with the previous one |

On the plan:

| Key | Effect |
| --- | --- |
| `titles` | Titles written word by word: `[{"id", "style": "film", "at_shot", "offset", "dur", "step", "lift", "text"}]` |
| `impacts` | One word in thick type across the frame: `[{"id", "text", "at_shot", "offset", "dur", "px", "veil"}]` |
| `inserts` | A still image over the shot: `[{"id", "src", "at_shot", "offset", "dur", "x", "y", "h"}]` |
| `frame` | A thin border over the whole film: `{"px": 18, "color": "#ffffff"}` |
| `flashes` | Film burns laid over the image in screen mode |
| `capsule` | `true`: three uncropped 16:9 windows stacked in 9:16 |
| `legend_color`, `caption_outline` | Legend colour (`#rrggbb`), outlined captions over bright images |
| `son` | Per-voice loudness preparation, read by `son_prepare.py` (see `docs/how-to/work-on-sound.md`) |
| `oeuvres`, `chronologie` | Facts checked by the lint: works shown, order of events |
| `silences_justifies`, `acceleres_valides`, `musique_choisie_par_le_createur` | Exceptions you chose, so the lint stops flagging them |

## A minimal plan

```json
{
 "title": "First video",
 "format": "portrait",
 "grade": {"look": "documentaire-v1", "adjust": {"exposure": 0.05}},
 "shots": [
  {"id": "talk", "src": "assets/selects/0108-2.4-9.5.mp4", "in": 0.2, "dur": 5.8, "note": "the sentence that sets the scene"},
  {"id": "gesture", "src": "assets/selects/0001-1-7.mp4", "in": 0.5, "dur": 3.5, "note": "gesture in real time"}
 ],
 "captions": {"style": "documentaire", "words_dir": "/absolute/path/to/review/words", "segments": [{"shot": "talk"}]},
 "contexte": {"phrase": "the studio is being emptied before a move", "plan": "talk"}
}
```

Then `python3 -I tools/edit_lint.py edits/<video>/plan.json`: an `ERREUR` blocks the render, an `ATTENTION` asks for a look.
