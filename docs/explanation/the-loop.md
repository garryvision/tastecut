# The loop: how tastecut learns your taste

This page describes the method, independent of any style. The tools implement it; the profile fills it with one person's taste.

## What the system starts from

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../diagrams/inputs-dark.svg">
  <img alt="Two inputs come before any footage: the vision you give, and a watch of your niche whose references are broken down and matched to your own footage; both are read before every brief" src="../diagrams/inputs-light.svg">
</picture>

Two inputs come before any footage. Without them the editor can cut cleanly and still not know what it is aiming for.

| Input | Where it comes from | Where it lives | Tool |
| --- | --- | --- | --- |
| The creator's vision | Given by the creator: reference videos or images, and either the vibe in a few words or a written description of what they want | `profile/VISION.md`, read before every brief | (the agent) |
| Watching the niche and around it | Detected by the system: Reels that outperform their own account, read through the Meta API; a reference is broken down shot by shot, then matched to the creator's footage | `profile/watched-accounts.md`, `review/structures/` | `veille_reels.py`, `fiche_reference.py`, `pont_structure.py` |

The vision says where to go; the rules learned from feedback (`profile/RULES.md`) say what the editor learned on the way. The watch never copies a video: it gives a structure, and the bridge looks for that structure in what the creator really filmed.

## The chain of one video

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../diagrams/edit-chain-dark.svg">
  <img alt="The chain of one video: look, chapters, brief, select, plan, render, with your rules read before every brief and every plan" src="../diagrams/edit-chain-light.svg">
</picture>

| Step | What happens | Tool |
| --- | --- | --- |
| 1. Ingest | One contact sheet per filming day: a thumbnail per clip, sound previews, metadata. Sources are only read. | `day_intake.py`, `rush_proxy.py`, `proxy_sheets.py` |
| 2. Listen | Speech detection first, Whisper only on speech (Whisper invents text on silence). A vocabulary file fixes the words it keeps mishearing. | `transcribe_proxies.py`, `word_timestamps.py`, `tools/lexique.json` |
| 3. Orchestrate | Split the day into chapters (place, time, people, what happens), then propose the videos the material can really carry. No quota. | `presets.py matiere`, `faits.py` |
| 4. Brief | One page per video: angle, what the viewer should feel, hook, the material that keeps each promise, length, template. | `brief.py new` |
| 5. Select | Watch the candidate shots in motion and at phone size. Record a selection table in `REVIEW.md`: source, in-point, action, sharpness, crop, kept or rejected, and why. | `import_selects.py`, `crop_review.py`, `stability.py` |
| 6. Plan | Write `plan.json`: shots, voice-over, captions, legends, grade. A script builds the HyperFrames composition from it. | `build_edit.py` |
| 7. Lint | Measurable rules, before any render. An error blocks; a warning asks for a look. | `edit_lint.py`, `opening_check.py`, `cut_audio_check.py` |
| 8. Verify | A fresh Claude, which did not make the cut, gets the plan, frames and rules, with one job: find reasons to reject. | `verify_edit.py` |
| 9. Export | Render, loudness normalisation, final file report. | `finish_export.sh` |
| 10. Review | The creator watches and talks. Each remark goes into `REVIEW.md` with one verdict: valid, correction, redo. | `revue.py`, `timeline_review.py` |
| 11. Learn | Remarks are sorted into families. The registry measures whether first versions get better. | `retours.py`, `registre.py` |

## Principles

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../diagrams/taste-loop-dark.svg">
  <img alt="The taste loop: your exact words are kept, a remark said twice becomes a rule, a measurable rule becomes a check, and the next cut reads your taste profile before it starts" src="../diagrams/taste-loop-light.svg">
</picture>

These came out of months of real feedback on real videos. Each one names the failure it prevents.

1. **The editor owns its choices.** The agent picks the shots and says so. Blaming the footage hides a selection that was never compared. Before recommending a reshoot, it must show that the alternatives were watched.
2. **Never show a version you would not post.** The goal is a first version the creator can publish, and as few review rounds as possible.
3. **Text is cheap, images are expensive.** Look at each frame once and write what you saw. Decide on paper, then build.
4. **Plan, don't hand-write.** The composition is generated from `plan.json`. You change the plan, never the generated HTML. This makes every edit reproducible and testable.
5. **Exact words, not summaries.** Feedback is stored as said, with the version and the moment it targets. A paraphrase loses the part that mattered.
6. **A rule needs a repetition.** One remark is a correction for this video. The same remark twice becomes a rule in `profile/RULES.md`. An untested stylistic idea stays labelled as a hypothesis.
7. **Measure what can be measured.** A cut inside a word, a frozen final shot that lasts too long, captions in the zones the app hides: these become lint checks. Taste (shot choice, rhythm, meaning) is never "passed" by a clean lint.
8. **Two optimists agreeing is not a check.** The agent that cut a video keeps the assumptions behind its mistakes. The verification runs in a fresh context, with the rules and the frames only.
9. **Few renders, two videos at a time.** Every check that needs no render runs before it; a draft is looked at before the version you see, which is rendered once; when only the sound changes, only the sound is redone. No more than two videos are worked on at once.
10. **One discussion per video.** Orchestration happens once for the whole day; each video then gets its own conversation, started from its brief. Long conversations cost more and summarise away details.
11. **Three refusals send it back to the angle.** After three rejected versions, stop correcting and question the idea itself.
12. **Emotion and story before technique.** Judge the cut first, then colour, sound and captions (Walter Murch's rule of six).
13. **Write it when it happens.** One fact lives in one place; everywhere else links to it. Documentation written at the end of a session is documentation lost.

## Where things live

| What | Where |
| --- | --- |
| Feedback, selection table and status of one video | `edits/<video>/REVIEW.md` (front matter: `reel`, `statut`, `versions`, `v01_postable`, `valide_le`, `preset`) |
| The brief of one video | `edits/<video>/BRIEF.md` |
| What the creator aims for, with references | `profile/VISION.md` |
| Rules learned from feedback | `profile/RULES.md` |
| Kinds of videos and when they apply | `tools/templates/presets.json` |
| Words Whisper keeps getting wrong | `tools/lexique.json` |
| Whether the system is learning | `ROADMAP.md` (rewritten by `registre.py`), `review/retours.jsonl` (`retours.py`) |
