# Architecture

This page is the map: where each thing lives, how the parts talk, and what must never break. Read it before changing a tool. For the method itself, see `docs/explanation/the-loop.md`.

## Bird's-eye view

tastecut turns a folder of raw footage into a rendered video, then turns the creator's feedback into rules. Three actors share the work:

- **The creator** films and reviews. Their words are the only judge of taste.
- **The agent** (Claude Code, following `AGENTS.md`) makes every editorial choice: angle, shots, in and out points, rhythm.
- **The tools** (`tools/*.py`) are the hands: they look, measure, build and render, but never choose.

Everything between the agent and the render goes through one file per video, `edits/<video>/plan.json`. The agent writes the plan; `build_edit.py` turns it into a HyperFrames composition; the CLI renders it.

## Codemap

Tools are grouped by the stage of the chain they serve. Each one documents itself in its docstring (`--help`); the generated list is `docs/reference/tools.md`.

| Stage | Tools | What to know |
| --- | --- | --- |
| Ingest | `day_intake.py`, `rush_proxy.py`, `proxy_sheets.py`, `sample_block.py`, `motion_curve.py`, `motion_summary.py`, `broll_detect.py`, `rush_search.py`, `shot_log.py` | Read the day's folder, write contact sheets, proxies and motion curves under `review/` or `derush/`. The cloud shot log and the footage search are optional. |
| Listen | `word_timestamps.py`, `transcribe_proxies.py`, `transcribe_selects.py`, `lexicon.py`, `speech_flubs.py`, `music_detect.py` | Speech detection (Silero) first, then whisper.cpp on speech only. `tools/lexique.json` fixes recurring mistakes. |
| Orchestrate | `presets.py`, `faits.py`, `brief.py` | Kinds of videos (`templates/presets.json`), fact sheets, one brief per video. |
| Select | `import_selects.py`, `timelapse_select.py`, `crop_review.py`, `crop_propose.py`, `stability.py`, `shot_fallback.py` | Cut the chosen intervals into `edits/<video>/assets/selects/<rush>-<start>-<end>.mp4`. |
| Build | `build_edit.py`, `caption_groups.py`, `habillage.py`, `mouvement.py`, `declinaison.py` | `plan.json` → `index.html`. Format specs (sizes, caption style) live in `build_edit.py`. |
| Check | `avant_rendu.py`, `edit_lint.py`, `opening_check.py`, `cut_audio_check.py`, `audio_cuts.py`, `safe_zones.py`, `approval_sheet.py`, `verify_edit.py`, `backtest_verif.py` | Every check that needs no render runs first; the adversarial check in a fresh context after; the checker itself is replayed on past verdicts. |
| Export | `finish_export.sh`, `render_cache.py`, `son_prepare.py`, `voix_isoler.py`, `loudness_report.py`, `banc_rendu.py`, `covers.py` | Render, two-pass loudness, final report; a render whose inputs did not change is reused. |
| Learn | `revue.py`, `timeline_review.py`, `retours.py`, `registre.py`, `ab_paire.py`, `doc_check.py` | Feedback into `REVIEW.md`, families of remarks, the registry in `ROADMAP.md`, opening pairs. |
| Publish | `review_queue.py`, `publish_sheet.py`, `descriptions.py`, `ig_publish.py`, `ig_r2.py`, `ig_planif.py`, `ig_planif_worker/`, `lot.py`, `lot_envoi.py` | Optional. Review page of a day, then Meta's API in two steps; trial Reels go through a signed R2 link; scheduling runs in a Cloudflare Worker; or a batch (`lot/1`, `tools/schemas/`) sent to a validation app. |
| Measure | `ig_stats.py`, `ig_account.py`, `ig_cloud.py`, `ig_hebdo.py`, `ig_stats_worker/`, `reel_stats.py`, `etages.py`, `ab_registry.py`, `veille_reels.py` | Optional. Dated readings in `review/`, notes in `reports/`, funnel stages, the A/B protocol, watched accounts. |
| Connect | `ig_reglages.py`, `ig_workers_compte.py`, `ig_keychain.sh`, `ig_keychain_r2.sh`, `ig_renew.py`, `ig_check.py`, `ig_status.py`, `ig_probe.py`, `ig_r2_check.py`, `ig_schedule_install.sh` | Keys into the macOS keychain, read-only checks of the token, the account and R2, the daily reading job. |
| Plumbing | `heavy.py`, `heavy_queue.py`, `heavy_journal.py`, `heavy_notify.py`, `heavy_capacite.py`, `ecriture_partagee.py`, `file_attente.py`, `schema_check.py` | One heavy step at a time per lane; shared files written under a lock. |

Data and taste:

| Path | Holds |
| --- | --- |
| `edits/<video>/` | `BRIEF.md`, `plan.json`, `REVIEW.md`, the generated HyperFrames project, `renders/` |
| `review/` | Contact sheets, transcripts, word timestamps, verification files (ignored by Git) |
| `profile/RULES.md` | The rules learned from feedback |
| `profile/watched-accounts.md` | The accounts whose outliers `veille_reels.py` looks for |
| `reels/`, `reports/` | One note per Reel (descriptions, publishing block), statistics notes, weekly reports (ignored by Git) |
| `tools/templates/` | Presets, colour look, caption charter, brief, review and approval pages, fonts, LUTs |
| `ROADMAP.md` | The registry rewritten by `registre.py`, and the dated log of changes to the system |
| `docs/decisions/` | Why the system is built this way, one decision per file |

## Invariants

These hold everywhere. A change that breaks one is a bug, even if the tests pass.

1. **Source footage is read, never written.** No tool moves, converts in place or deletes a rush.
2. **`plan.json` is the source of a video.** `index.html` is generated; editing it by hand is lost at the next build.
3. **Tools measure, the agent decides.** A tool may warn or block; it never picks a shot.
4. **Every timestamp is a rush time.** Selects encode their source start in their name; word timestamps are per rush.
5. **One heavy encode at a time.** Heavy steps take a ticket in the queue (`heavy_queue.py`); a step whose twin is already running joins it instead of running twice.
6. **The creator's words are kept as said.** Summaries go next to the quote, never instead of it.
7. **A clean lint is not an approval.** Taste is judged by the creator, then recorded.
8. **Nothing is published without the creator's "publish" on the exact version.** `publish` and the Worker refuse a file that changed since it was validated.
9. **Keys never leave the keychain.** Tools read them, print their length at most, and send tokens in a header, never in a URL.
10. **Readings are appended, never rewritten.** A statistic the API stops giving stays in the files; a missing value is empty, never zero.

## Cross-cutting concerns

- **Language.** Many messages, templates and status values are in French (`validé`, `retenu`, `ERREUR`, `ATTENTION`): the system was first built in French. Transcription defaults to French (`-l fr`).
- **Optional dependencies.** numpy and OpenCV enable the opening check, crop proposals and stability analysis; without them the lint still runs and says which check is unavailable.
- **Caches.** Proxies, transcripts and renders are cached by content: re-running a step is cheap, and a render with identical inputs is reused (`render_cache.py`).
- **HyperFrames version.** Pinned in `tools/templates/hyperframes-version.txt` and every `package.json`, so an old project re-renders identically.
- **Settings.** Publishing reads `TASTECUT_IG_USER_ID`, `TASTECUT_META_APP_ID`, `TASTECUT_KEYCHAIN_ACCOUNT`, `TASTECUT_R2_BUCKET`, `TASTECUT_STATS_WORKER_URL`, `TASTECUT_TZ` (time zone, Europe/Paris by default) and `TASTECUT_COMPTE` (one of several accounts, none by default) from the environment (`ig_reglages.py`); `ig_schedule_install.sh` copies them into the daily job. The Workers read the account id from their own secret `IG_USER_ID`, one Worker of each kind per account.
