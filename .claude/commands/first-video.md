---
description: Edit a first video from a folder of raw footage, end to end, and collect the creator's feedback
argument-hint: <folder of raw footage>
---

Edit a first video with the creator, from the footage in: $ARGUMENTS

If no folder was given, ask for it. Follow `AGENTS.md`. Keep the conversation short and concrete: the creator should see a video within the hour, not a lecture.

1. **Check the setup.** Run `./setup.sh --check`. If something is missing, say what and offer to run `./setup.sh`.
2. **Their vision first.** If `profile/VISION.md` still holds the example row, ask for it: references (videos, images or accounts they love, links or files) and what they want, either as a vibe in a few words or as a written description. Write it in `profile/VISION.md`, in their words.
3. **Three questions, one at a time:** who the video is for; what the viewer should feel or remember; which reference of the vision this one is closest to, and why. Write the answers at the top of the brief.
4. **Look at the footage.** `python3 -I tools/day_intake.py "<folder>" --out review/intake-<name> --samples 8`, then open the contact sheet yourself and read it. Transcribe the clips with speech (`tools/word_timestamps.py`). Never modify the source files.
5. **Propose one angle**, in two sentences, grounded in what you saw and heard, with the shots that carry it. If the material carries several videos, name them and pick the strongest for now. Wait for the creator's go.
6. **Brief.** `python3 -I tools/brief.py new <date>-<slug>`, then fill `edits/<date>-<slug>/BRIEF.md`: one page.
7. **Select.** Fill `selection.csv` (`in_s`, `out_s`, `role`, `decision=retenu`, `raison`), write the selection table in `REVIEW.md` with the rejected candidates, then `python3 -I tools/import_selects.py review/intake-<name>/selection.csv --project edits/<date>-<slug>`.
8. **Plan and build.** Write `plan.json` (format, shots, captions with an absolute `words_dir`, `"grade": {"look": "documentaire-v1", "adjust": {…}}`, and `contexte`), then `build_edit.py` and `edit_lint.py`. Fix every ERREUR. Look at snapshots at the cuts.
9. **Render** once the checks pass: `python3 -I tools/avant_rendu.py edits/<date>-<slug>/plan.json`, a draft (`BROUILLON=1 tools/finish_export.sh …`), the adversarial check (`verify_edit.py`) and its fixes, then the version shown, rendered once with `tools/finish_export.sh edits/<date>-<slug> <date>-<slug>-v01`.
10. **Show it.** Give the path of the MP4 and ask the creator what they think, in their own words: what works, what bothers them, at which moment.
11. **Write the feedback down** in `REVIEW.md`, word for word, with its verdict, update the front matter and run `registre.py`. End by telling the creator, in two lines, what the system learned from this first review and what the next version will change.
