# Lint checks

`python3 -I tools/edit_lint.py edits/<video>/plan.json` runs before every render, inside `tools/avant_rendu.py` with the sound check and `hyperframes check`; `finish_export.sh` refuses to render a project whose checks are out of date. **ERREUR** blocks the render; **ATTENTION** asks for a look. Numbers refer to `profile/RULES.md`; 0 is a technical control. Taste is never checked: a clean lint is not an approval.

| Check | Level | Rule |
| --- | --- | --- |
| A cut falls inside a word, at the in or out point | ERREUR | 8 |
| The next word starts less than 150 ms after a cut | ERREUR | 8 |
| Less than 400 ms of silence after a cut | ATTENTION | 8 |
| A cut inside a word, measured on the sound itself | ATTENTION | 8 |
| Speech heard without captions | ERREUR | 6 |
| The opening shot comes back at the end of a video under five shots | ERREUR | 5 |
| A still final shot longer than 2.5 s | ATTENTION | 12 |
| A shot under 0.5 s, or a shot asking for more than its select holds | ATTENTION / ERREUR | 0 |
| Two shots showing the same passage of a clip | ATTENTION | 0 |
| More than 4 s without voice (warning), or an unjustified long silence | ATTENTION / ERREUR | 14, 17 |
| A wide, long speed-up with a small subject | ATTENTION | 14 |
| Music the creator did not choose | ERREUR | 15 |
| A speed-up on the creator's gestures, or right after a talking shot | ATTENTION | 20, 10 |
| Captions or legends in the zones the Reels interface hides | ERREUR / ATTENTION | 13 |
| A caption read faster than 20 characters per second, or too long for its line | ATTENTION | 0, 13 |
| A time or a date written on screen | ERREUR | 4 |
| A missing font | ERREUR | 0 |
| A grade without the profile's look | ERREUR | 0 |
| Log footage not proven converted to Rec.709 | ATTENTION | 0 |
| Stability not measured, or a shot judged shaky | ATTENTION | 0 |
| A plan outside its preset's ranges, or no preset named | ATTENTION | 0 |
| Facts: chronology, one work per video, reserved clips, ironic lines, missing context | ATTENTION | 0 |
| Opening: first frame, first visible change, leading silence (needs numpy) | ATTENTION | 0 |

Justifying an exception in the plan:

- `"silences_justifies": [{"de": "<shot>", "a": "<shot>", "raison": "…"}]` for a long silence you want;
- `"acceleres_valides": ["<shot>"]` for a speed-up you asked for;
- `"musique_choisie_par_le_createur": true` for music you chose.

Thresholds are named constants at the top of `tools/edit_lint.py` (for example `MIN_SHOT_S`, `MAX_SILENT_S`, `STATIC_END_MAX_S`, `CAPTION_MAX_CPS`). Change them to fit your taste.
