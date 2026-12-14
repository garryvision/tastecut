# Changelog

Changes to this repository, newest first, in the spirit of [Keep a Changelog](https://keepachangelog.com). Each entry says what changed for someone using it.

## Unreleased

- A batch for a validation app: `lot.py ajouter`, `pousser`, `etat` write the day's rendered versions in the `lot/1` format (`tools/schemas/lot-1.json`), with the md5 of each final render and its check results, and send them once each, resuming after a cut. Optional: nothing changes without `TASTECUT_OS_URL`.
- Several Instagram accounts and a chosen time zone: `TASTECUT_COMPTE` and `TASTECUT_TZ` (Europe/Paris by default, one account by default, so nothing changes without them); the Workers read the account id from their secret `IG_USER_ID` and refuse to start without it; `ig_workers_compte.py` writes one Worker configuration per account.
- Every check that needs no render runs first (`avant_rendu.py`); the render refuses an unchecked project; drafts at 15 fps, single passages, and sound-only re-renders.
- A time or a date written on screen is blocked by the lint.
- Each refused version records its cause; the registry counts causes.
- At most two videos worked on at once.
- Publishing and measuring, optional: a review page per day, covers, descriptions that learn from what you post, publishing through Meta's official API in two steps, trial Reels scheduled while the Mac is off, daily statistics, funnel stages, an A/B protocol for small accounts and watched accounts (`docs/how-to/publish-to-instagram.md`).
- The research behind publishing: `docs/explanation/publishing-research.md`.
- A new diagram, from a disk to Instagram and back; the capabilities diagram now shows twelve families.

## 2026-12-13: first public version

- The editing chain from raw footage to rendered video: ingest, transcription, brief, `plan.json`, build, lint, adversarial check, export.
- The feedback loop: exact words in `REVIEW.md`, rules in `profile/RULES.md`, registry in `ROADMAP.md`.
- The documentary studio profile as an example of taste.
- `setup.sh`, the `/first-video` command, the workflow diagram, the architecture map and the first decision records.
- Clips from any camera can be captioned (four-digit rush numbers), and a clip without speech no longer stops the transcription.
