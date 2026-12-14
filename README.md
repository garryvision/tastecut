# tastecut

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/hero-dark.svg">
  <img alt="tastecut, an AI video editor that learns your taste: a day of footage becomes a captioned vertical video, and your remark becomes a rule, then a check" src="docs/diagrams/hero-light.svg">
</picture>

**An AI video editor that learns your taste from your feedback.**

Open-source AI video editing agent for short-form video (Instagram Reels, YouTube Shorts, TikTok): it turns raw footage into edited vertical videos with word-for-word captions, smart 9:16 reframing from 4K, a proxy workflow, LUT colour grading, broadcast loudness, and optional auto-posting to Instagram through the official Graph API with daily Reels analytics, built for Claude Code, Codex or any coding agent that reads `AGENTS.md`, with HyperFrames, whisper.cpp and ffmpeg.

You film a day. Your coding agent (Claude Code, Codex, Gemini CLI…) watches the footage, listens to what was said, proposes the videos the material can carry, cuts one, checks it against your rules, renders it with [HyperFrames](https://hyperframes.heygen.com) and shows it to you. You say what is wrong, in your own words: the image, the rhythm, the sound, a caption, a crop. The system writes your exact words down, turns the remarks that keep coming back into rules, and turns the rules it can measure into automatic checks. The next edit starts closer to what you would have done.

If you want, the chain goes further: the versions you approve are published to Instagram as trial Reels, scheduled even when your Mac is off, and their statistics come back every day to tell which openings, formats and music held viewers. Nothing is published without your "publish" on the exact version.

This is not a demo: the system is used every day to edit short documentary videos (Instagram Reels) from raw footage. Everything that encodes taste is a file you can read and change. [Version française : README.fr.md](README.fr.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/overview-dark.svg">
  <img alt="tastecut at a glance: two inputs, a night factory, the cut, two checks, your review, and two loops that learn, from you and from your viewers" src="docs/diagrams/overview-light.svg">
</picture>

## Why it exists

Turning a day of footage into a 30-second video takes hours, and most of that time goes to watching. AI editors that cut on silences or on a transcript are fast, but they do not see the image, they do not know why you filmed, and they never get better at your taste. tastecut takes the other road: an agent that watches, chooses, explains each choice, and is corrected by you until its first versions are ones you would post.

## What it can do

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/capabilities-dark.svg">
  <img alt="What tastecut starts from, two inputs, and what it can do, in twelve families" src="docs/diagrams/capabilities-light.svg">
</picture>

### Look at a day of footage
- **Contact sheets** of a filming day: a thumbnail per clip, sound previews, metadata, a gallery to scroll. Your files are only read, never moved or modified.
- **A proxy workflow for 4K**: the agent never watches the heavy files. Light proxies (360p, 2 frames per second, log converted on the way) are cut in chunks with their offset kept, so every note points back to the exact second of the 4K clip. Contact sheets are proportional to duration, with an extra frame at each visible change, so a long clip hides no action.
- **Motion without looking**: a motion curve per second of each clip, summarised into calm, active and camera-moving segments, to find the action in an hour of footage before opening a single frame.
- **B-roll detection**: the shots filmed to illustrate, without speech, found across the day.
- **Search your footage in words** (optional): "the moment I lift the canvas" returns the matching passages, from a local index of the proxies ([SentrySearch](https://github.com/ssrajadh/sentrysearch), on the Mac, nothing uploaded).
- **Optional cloud shot log**: a video model (through [OpenRouter](https://openrouter.ai)) watches every proxy with sound and notes action, words, sharpness, 9:16 suitability and hook potential. Each answer is cached and never paid twice.

### Hear what was said
- **Voice detection first** ([Silero VAD](https://github.com/snakers4/silero-vad)), Whisper only on speech: Whisper invents text on silence and music, so it never sees them.
- **Word-level timestamps** (whisper.cpp with DTW), re-aligned on the original clip time, with known hallucinations filtered out.
- **Your vocabulary**: names, places and expressions are given to Whisper as a spelling hint, and every mistake you report is corrected automatically from then on (`tools/lexique.json`).
- **Speech flubs**: stutters, false starts, repeated phrases and multiple takes are listed for review, never cut automatically.
- **Music detection** (advanced, optional): separates voice from music second by second and transcribes the isolated voice.

### Start from your vision and from what works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/inputs-dark.svg">
  <img alt="Two inputs come before any footage: the vision you give, and a watch of your niche whose references are broken down and matched to your own footage; both are read before every brief" src="docs/diagrams/inputs-light.svg">
</picture>
- **Your vision**: reference videos or images, and the vibe in a few words or a written description of what you want. Asked once at the start, kept in `profile/VISION.md`, read before every brief.
- **Reference breakdowns**: a Reel you admire is broken down shot by shot (opening, rhythm, text, sound) with its measures filled in, then a bridge looks in your own footage for what could carry the same structure.
- **Hook sentences**: the sentences you said while filming that could open a video, found in the transcripts and kept or dropped by you.
- **A catalogue of your footage**: every moment described in text with a controlled vocabulary, a map of each filming day and of what was already taken from it, and a reserve of the best unused moments.

### Decide what to make
- **Kinds of videos** (presets): fourteen ship with the example profile, from "strong sentence to camera" and "gesture then result" to "steps of a work", "material observation" or "a dynamic day". Each one says when it applies, what to check, its layouts, length, structure and rules. New ones start as `a_tester`; only you mark one `valide`.
- **Chapters of the day** before ideas: place, time, people, what happens, then the videos each chapter can carry.
- **Fact sheets** that the lint enforces: the work and its stage in each clip, chronology, clips reserved for other videos, ironic lines that must not be taken literally, and the context a stranger needs.
- **A one-page brief** per video: angle, what the viewer should feel, hook, the material that keeps each promise, length, traps.

### Choose and frame the shots
- **A selection table** in each video's `REVIEW.md`: candidates watched in motion and at phone size, kept or rejected, with the reason.
- **Selects cut from the 4K source**, kept up to UHD width: a 9:16 crop of a 1080p landscape frame would keep only about 340 pixels, so the vertical version is reframed from the 4K original and stays sharp at 1080 × 1920.
- **Smart vertical reframing**: a sheet shows what a 9:16 crop keeps, a tool proposes the fixed crop of each shot from where the image moves and holds detail, and a whole landscape edit is declined to portrait automatically, shot by shot, from the 4K source.
- **Timelapses from 4K**: an accelerated select is made directly from the raw clip into one light file, instead of importing minutes of 4K.
- **Stability**: measures drift (intended motion) and shake second by second, judges each shot, and stabilises a doubtful one with the smallest crop it can (refused beyond 1.15×).

### Build the edit

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/edit-chain-dark.svg">
  <img alt="The chain of one video: look, chapters, brief, select, plan, render, with your rules read before every brief and every plan" src="docs/diagrams/edit-chain-light.svg">
</picture>
Everything is written in one `plan.json` per video and turned into a HyperFrames composition by a script, so every version is reproducible. It supports:
- **word-for-word captions** in a sober documentary style, with emphasised phrases held on screen;
- **L-cuts and J-cuts** (the voice continues over the action, or arrives before the image), **dissolves**, speed changes and ramps;
- **very slow zooms and pull-backs** to give life to still shots;
- **quote cards**, **corner legends** (a lab-notebook look), **titles written word by word**, **impact words** across the frame, **still-image inserts**, a **thin frame**, **film burns**;
- **layouts**: full 9:16, full 16:9, a 16:9 image kept whole inside 9:16, three 16:9 windows stacked in 9:16 (capsule).

The full list of keys: [docs/reference/plan-json.md](docs/reference/plan-json.md).

### Colour
- A **primary correction** measured for each filming session (exposure, contrast, whites, blacks, saturation, curves), with a **look** laid on top: colour wheels, grain, and an optional LUT at the intensity you choose.
- **Log footage**: convert DJI D-Log M (or your camera's log) to Rec.709 with the official LUT before grading.
- **Your own LUTs** and looks: [docs/how-to/use-your-own-lut.md](docs/how-to/use-your-own-lut.md).

### Sound
- Per-shot **volume**, **ducking envelopes** and **fades**; room sound by default, music only when you choose it.
- **Voice isolation**: a voice can be separated from road, wind or room noise (Demucs) before mixing.
- **Per-voice preparation**: each voice and ambience brought to a measured loudness before mixing, with filters, compression and limiter ceilings, so cuts between a car and a quiet studio do not jump in level.
- **Final master**: two-pass loudness normalisation (−14 LUFS, true peak −1.5 dB by default), an optional voice chain (high-pass, denoise, EQ, compressor, de-esser), a quiet mode for ambience-only videos, or any target you set.
- **Sound reports**: loudness, dynamics, background level in the pauses, micro-silences, and level jumps at every cut.

More: [docs/how-to/work-on-sound.md](docs/how-to/work-on-sound.md).

### Check before you watch

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/verification-dark.svg">
  <img alt="Check before you watch: the lint, an approval sheet and a fresh Claude come before the render, and the checker is itself replayed on versions you already judged" src="docs/diagrams/verification-light.svg">
</picture>
- **About thirty measurable checks** before any render: a cut inside a word, speech without captions, captions or legends in the zones the Instagram interface hides, captions read too fast, a frozen final shot that lasts too long, a long silence nobody justified, music you did not choose, sped-up gestures, unmeasured stability, missing fonts, and the opening (first frame, first visible change, leading silence). An error blocks the render; a warning asks for a look. [docs/reference/lint-checks.md](docs/reference/lint-checks.md).
- **An approval sheet**: one page with the opening, a frame just after each cut, each card and the end, before the slow render.
- **An adversarial check**: a fresh Claude, which did not make the cut, gets the plan, the frames, the lint and your rules, with one job: find the reasons to refuse this version.
- **A checker that is checked**: the adversarial verifier is replayed on past versions whose verdict you already gave, to measure how often it agrees with you.

### Review and learn

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/taste-loop-dark.svg">
  <img alt="The taste loop: your exact words are kept, a remark said twice becomes a rule, a measurable rule becomes a check, and the next cut reads your taste profile before it starts" src="docs/diagrams/taste-loop-light.svg">
</picture>
- **Review sessions**: the versions waiting for you open one after the other; you speak or type; each remark is filed with a verdict (valid, correction, redo), and the session time is measured. Voice memos are transcribed locally.
- **An editing table**: the finished video above tracks of rectangles, like an editing app, to point at a moment.
- **Feedback families**: every remark ever made, sorted by kind (comprehension, dead time, shot choice, technique, taste…), to see which ones keep coming back.
- **The registry**: the share of first versions you could post, and the number of versions per validated video. These two numbers say whether the system is learning your taste.
- **Opening tests**: two versions that differ only by their opening, to learn which hooks hold viewers.

### Publish and measure (optional)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/publish-dark.svg">
  <img alt="From a disk to Instagram and back: approved videos are published, measured, and their numbers feed the next edit" src="docs/diagrams/publish-light.svg">
</picture>

- **A review page per day**: every finished video of the day with its four covers and its description proposals, the agent's picks marked, and three buttons per video (valid, correct, reject). One click copies all your decisions back to the agent.
- **Covers** made from the 4K source or the finished frame, graded like the video, with the title kept out of the zones the interface hides.
- **Descriptions that learn your voice**: the proposals are compared with what you actually posted (which one, whether it was the agent's pick, how you rewrote it), and the next proposals start from there.
- **Publishing through Meta's official API**, in two steps so nothing goes out by accident: `prepare` sends the video and shows nothing, `publish` needs the code it printed and refuses a file that changed since. Trial Reels by default (shown to non-followers first), with your cover. Keys stay in the macOS keychain.
- **Scheduling, Mac off**: a Cloudflare Worker publishes trial Reels at the planned time, refuses a file that differs from the validated one, never publishes more than six hours late, and alerts your phone.
- **Statistics every day**: views, reach, watch time, skip rate, shares, saves and followers, per Reel and per account, kept as dated rows that are never rewritten (the API forgets after 30 days; your files do not). A second Worker takes the reading while the Mac sleeps, and a weekly report is written on Sundays: numbers only, no advice.
- **Learning from real views**: each Reel judged on the indicator of its funnel stage (discovery, relationship, conversion), openings, formats and music compared on real views, and A/B tests counted with a protocol built for small accounts, where one Reel is one observation.
- **Watching other accounts**, in your niche and around it: the Reels that outperform their own account's median, among the accounts you follow, ready to be broken down as references.
- **Trending sounds**: the week's trending sounds from the Instagram library, and publishing with a sound and collaborators.

Set up: [docs/how-to/publish-to-instagram.md](docs/how-to/publish-to-instagram.md). The research behind each choice (trial Reels, the recommendation system, openings, A/B tests with few views, music rights, safe zones): [docs/explanation/publishing-research.md](docs/explanation/publishing-research.md).

### Built to run on a laptop

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/night-factory-dark.svg">
  <img alt="The night factory: a day plugged in the evening is ready by morning, proxies, words, shot notes, sheets, fact sheet and catalogue done while you sleep" src="docs/diagrams/night-factory-light.svg">
</picture>
- **A night factory**: plug in a day of footage in the evening, find it ready in the morning. Each night the new days get their proxies, transcripts, contact sheets, a description of every clip by a video model (about $0.09 per hour of footage), a fact sheet and their place in the footage catalogue, then the reserve of best moments is rebuilt. It runs only on mains power, stops at a set hour, and a step you are waiting for always passes first (`tools/usine_nuit.py`).
- **One heavy step at a time**: renders, encodes and analyses take a ticket in a queue with lanes and a memory guard, so several editing sessions can run side by side without freezing the Mac. Each step is measured, so you know what your machine can run at once.
- **Nothing done twice**: proxies, transcripts and model answers are cached, and a render whose inputs did not change is reused.
- **Checks before renders**: every check that needs no render runs first, the render refuses an unchecked project, and when only the sound changed only the sound is redone (about 20 seconds instead of a full render).
- **Render settings measured, not guessed**: a test bench compares HyperFrames render options on your machine and keeps the fastest that matches.
- **HyperFrames pinned**: an old project re-renders identically months later.

## Give feedback on anything

You never need to know where things live. Say it; the agent files it.

| You say… | It lands in | What changes |
| --- | --- | --- |
| "The shot jumps, it starts too late" | `REVIEW.md`, then a rule if it comes back | In and out points; a rule like "start just before the gesture" |
| "Too long", "nothing happens here" | `REVIEW.md`, feedback family "dead time" | The cut; a lint threshold if it repeats |
| "The sound is too loud", "the voice is buried" | `REVIEW.md` and the plan's sound settings | Target loudness, voice chain, per-voice levels |
| "That caption says 'bonnes', I said 'boss'" | `tools/lexique.json` | Every future transcript, automatically |
| "The canvas is cut off" | `REVIEW.md`, then `profile/RULES.md` | The crop or the layout; "the object stays whole" |
| "I don't like this music" | `REVIEW.md` | Music removed; the lint blocks music you did not choose |
| "Too sped up, I look like Charlie Chaplin" | A rule, then a check | Speed-ups flagged on your gestures |
| "This kind of video works" | `tools/templates/presets.json` | The preset moves to `valide` |
| You rewrite a description before posting it | `review/descriptions-bilan.md` (`tools/descriptions.py`) | The next description proposals |
| "This opening held people" | `tools/ab_registry.py`, after the 7-day reading | A rule, once tests agree often enough |

How a remark becomes a rule, then a check: [docs/how-to/give-feedback.md](docs/how-to/give-feedback.md).

## Make it yours

The shipped **documentary studio** profile is one taste among many. Everything that encodes it is a text file:

| To change… | Edit | Guide |
| --- | --- | --- |
| What you aim for, with references | `profile/VISION.md` | [make-your-profile](docs/how-to/make-your-profile.md) |
| Your rules | `profile/RULES.md` | [make-your-profile](docs/how-to/make-your-profile.md) |
| The kinds of videos you make | `tools/templates/presets.json` | [create-a-video-template](docs/how-to/create-a-video-template.md) |
| Colour | a look file in `tools/templates/`, your LUTs in `tools/templates/luts/` | [use-your-own-lut](docs/how-to/use-your-own-lut.md) |
| Sound targets | `finish_export.sh` options, the plan's `son` list | [work-on-sound](docs/how-to/work-on-sound.md) |
| Your names and words | `tools/lexique.json` | [make-your-profile](docs/how-to/make-your-profile.md) |
| Caption style, sizes, safe zones | `tools/build_edit.py` (format specs), `tools/templates/edit.css` | [make-your-profile](docs/how-to/make-your-profile.md) |
| A new automatic check | `tools/edit_lint.py` | [give-feedback](docs/how-to/give-feedback.md) |
| What the adversarial checker looks for | `tools/templates/verifier.md` | [make-your-profile](docs/how-to/make-your-profile.md) |
| How the agent works with you | `AGENTS.md` | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Publishing, scheduling and statistics | `TASTECUT_*` settings, the Workers in `tools/ig_planif_worker/` and `tools/ig_stats_worker/` | [publish-to-instagram](docs/how-to/publish-to-instagram.md) |
| The accounts you watch | `profile/watched-accounts.md` | [publish-to-instagram](docs/how-to/publish-to-instagram.md#watch-other-accounts) |

You do not have to edit them by hand: tell the agent what you want ("my videos are about cooking, upbeat, captions only on key lines"), and it adapts the files with you.

## Works with your agent

The editing agent is whatever coding agent you use, guided by `AGENTS.md`, the open instruction file most agents read.

| Agent | How it reads the instructions | First video |
| --- | --- | --- |
| [Claude Code](https://claude.com/claude-code) | `CLAUDE.md` points to `AGENTS.md` | `/first-video <folder>` |
| [Codex](https://openai.com/codex) | `AGENTS.md` natively | "Follow `.claude/commands/first-video.md` with `<folder>`" |
| [Gemini CLI](https://github.com/google-gemini/gemini-cli) | `GEMINI.md` points to `AGENTS.md` | same sentence |
| Cursor and other agents | `AGENTS.md` | same sentence |

What matters is the model. Editing means looking at contact sheets and frames, holding a long context, and judging rhythm and meaning, so use a frontier model that **reads images** and handles long agentic work (for example Claude Opus or an equivalent top model from your provider). Smaller models do well on the mechanical steps (renders, checks, applying a decided change): the repository ships an executor agent for that.

Two conveniences are specific to Claude Code: the `/first-video` slash command (other agents read the same file as instructions) and the automatic adversarial check, which calls `claude -p` in a fresh context. With another agent, `verify_edit.py` writes the checker's brief to `review/verification-consigne.md`: give it to a fresh session of your agent and save its answer as the script explains.

## Quick start

```bash
git clone https://github.com/garryvision/tastecut.git
cd tastecut
./setup.sh          # installs ffmpeg, node, whisper.cpp and the speech models
claude              # or codex, gemini…: open your agent in the folder
```

Then, in Claude Code (with another agent, ask it to follow `.claude/commands/first-video.md`):

```
/first-video ~/Movies/my-shoot
```

The agent asks for your vision (a few references, the vibe or a description of what you want), then three questions about the video, looks at your footage, proposes an angle, writes a brief, cuts a first version, checks it, renders it and asks for your feedback. Plan about an hour, most of it rendering and watching.

## Requirements

- macOS on Apple Silicon (Metal is used by whisper.cpp and the renders)
- A coding agent with a frontier, image-reading model: [Claude Code](https://claude.com/claude-code) (recommended), Codex, Gemini CLI or another agent that reads `AGENTS.md`
- [Homebrew](https://brew.sh); `setup.sh` installs the rest: ffmpeg, Node 20+, Python 3.12+, whisper.cpp, and about 1.6 GB of speech models in `~/.cache/whisper-models`
- Optional: numpy and OpenCV (opening check, crop proposals, stability analysis); an OpenRouter key (`OPENROUTER_API_KEY`) for the cloud shot log; PyTorch and Demucs for music detection
- Optional, to publish and measure: an Instagram professional account linked to a Facebook Page, a free Meta developer app, and a free Cloudflare account (R2, Workers)

`./setup.sh --check` tells you what is missing without installing anything. Any camera works: phone, action camera, mirrorless, DJI.

## What is in the box

```
.claude/          the /first-video command and a mechanical executor agent
docs/             documentation, sorted by need (tutorial, how-to, reference, explanation)
  decisions/      why the system is built this way, one decision per file
  diagrams/       the diagrams of this page, light and dark, English and French
edits/            one folder per video: BRIEF.md, plan.json, REVIEW.md, renders
profile/          your taste: VISION.md, what you aim for; RULES.md, read by the adversarial check; the accounts you watch
tools/            about eighty Python tools, each documented in its docstring (--help)
  ig_*_worker/    the two Cloudflare Workers: scheduled publishing, readings while the Mac sleeps
reels/, reports/  created when you publish: one note per Reel, statistics, weekly reports (kept out of Git)
  templates/      presets, colour look, caption charter, brief and review pages, fonts, LUTs
AGENTS.md         instructions for the editing agent (CLAUDE.md points to it)
ARCHITECTURE.md   the map: where each thing lives, and the invariants never to break
ROADMAP.md        the registry: first versions you could post, versions per validated video
```

Start with [docs/README.md](docs/README.md) to find the right page, or [ARCHITECTURE.md](ARCHITECTURE.md) before changing a tool. Every tool is listed in [docs/reference/tools.md](docs/reference/tools.md).

## Known limits

- **French by default.** Transcription is set to French (`-l fr` in `tools/word_timestamps.py`), and some tool messages, templates and status values are in French: the system was first built in French. Claude reads both; change the language flag for other languages.
- **Built for one person.** No GUI, no accounts. You talk to your agent; the tools are the hands.
- **Vertical first.** The example profile targets Instagram Reels; landscape works, other platforms need their own safe zones.
- **Publishing is Instagram only, and partly manual.** The API cannot add music from Instagram's library, scheduling publishes trial Reels only, and sharing a trial with your followers is done in the app. Scheduled dates are read in Europe/Paris time until you change it.
- **The documentary look ships without its LUT**, which is commercial; it works as is, and you can add your own.
- **Shared as is.** Issues and ideas are welcome; support is not promised. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits

[HyperFrames](https://hyperframes.heygen.com) by HeyGen renders the videos. The system was developed with [Claude Code](https://claude.com/claude-code) by Anthropic and Codex by OpenAI, which do the editing. [whisper.cpp](https://github.com/ggml-org/whisper.cpp) and Silero VAD transcribe. Captions use [Jost](https://github.com/indestructible-type/Jost) (SIL Open Font License). The method borrows from documentary editors (Walter Murch's rule of six: emotion and story before technique) and from the NOWNESS short documentary style.

Created by [garryvision](https://github.com/garryvision). MIT License; third-party notices in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
