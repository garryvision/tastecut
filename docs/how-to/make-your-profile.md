# Taste profiles

The engine does not know what a good video is. The profile does. It is a handful of files, all plain text, that the agent reads and the tools enforce.

## Where taste lives

| File | What it holds | Read by |
| --- | --- | --- |
| `profile/VISION.md` | What you aim for: references (videos, images, accounts) and the vibe or a written description | the agent before each brief |
| `profile/RULES.md` | Rules learned from feedback, each with its reason | `verify_edit.py` (adversarial check), the agent before each cut |
| `tools/templates/presets.json` | Kinds of videos: when each applies (what was filmed), layouts, length, structure, status (`a_tester`, `propose`, `valide`) | `presets.py`, `brief.py`, `edit_lint.py` |
| `tools/templates/look-documentaire-v1.json` | Colour look laid over the per-session primary correction | `build_edit.py` |
| `tools/build_edit.py` (format specs) | Caption size and position, quote cards, legends, for landscape and portrait | `build_edit.py` |
| `tools/lexique.json` | Your names and expressions, given to Whisper and corrected after it | `word_timestamps.py`, `lexicon.py` |
| `tools/templates/verifier.md` | What the adversarial checker looks for | `verify_edit.py` |
| `tools/templates/shotlog_prompt.md` | What a video model notes when it watches long rushes | `shot_log.py` |

## The shipped profile: documentary studio

This repository was born editing an artist's studio footage for Instagram Reels, in a short documentary register. Its profile says, among other things:

- gestures in real time, never sped up; a shot starts just before the gesture and ends when it is done;
- the object shown stays whole in the frame (canvas, notebook, person); if 9:16 cuts it, keep the landscape frame or compose differently;
- every spoken word is captioned, word for word, in a sober documentary style;
- text on screen tells the truth (count before writing a number);
- no music unless the creator picks it; room sound by default;
- very slow zooms in and out to give life to still shots.

None of this is universal. A fitness coach, a cook or a skateboarder will want other rules. That is the point.

## Making it yours

1. **Give your vision** in `profile/VISION.md`: a few references and what you want, as a vibe or as a paragraph. The agent asks for it in the first session if the file still holds the example.
2. **Start from the shipped profile** and edit one video with it. Your first remarks will tell you what to change.
3. **Write your rules in `profile/RULES.md`**, under the `## Rules` heading, one numbered rule per line, each with the reason and the video that taught it. Keep untested ideas out, or mark them as hypotheses.
4. **Adapt the presets**: delete the kinds of videos you never make, add yours with status `a_tester`. Only you move a preset to `valide`.
5. **Fill `tools/lexique.json`** with your name, your places and your expressions.
6. **Colour**: `plan.json` takes `"grade": {"look": "documentaire-v1", "adjust": {"exposure": 0.05}}` (the look plus the primary correction measured for the session). The shipped lint requires a look: write your own look file next to it, with your LUT in `tools/templates/luts/` if you have one, or relax that check in `tools/edit_lint.py`.
7. **Let the loop do the rest.** After ten videos, `python3 -I tools/retours.py` shows which families of remarks keep coming back. A family that persists after its rule was written is a rule the agent does not apply: make it a lint check.
