# Work on sound

The default is room sound, cut with the image, normalised at export. Everything below is there for when you say "the sound is not right".

## Voice detection and transcription

- Speech is found first with Silero VAD (`whisper-vad-speech-segments`), then whisper.cpp transcribes only those zones, with word timestamps re-aligned on the clip. Without this step, Whisper writes invented sentences over silence and music.
- `tools/word_timestamps.py --wav <rush>.wav --out <words_dir>/<rush>.json`. A clip without speech gives an empty word list.
- Words Whisper keeps mishearing go in `tools/lexique.json`: `vocabulaire` is a spelling hint given before transcribing, `expressions` fixes words afterwards. Tell the agent "that caption says X, I said Y" and it adds the fix.
- `tools/speech_flubs.py` lists stutters, false starts and retakes on a speech clip, for you to choose the clean take.

## Music under speech (advanced)

`tools/music_detect.py` uses Demucs to separate voice from music second by second, and writes a voice-only WAV to transcribe when music plays. It needs PyTorch in its own environment:

```bash
python3 -m venv tools/.venv-audio
tools/.venv-audio/bin/pip install demucs soundfile torchaudio numpy
tools/.venv-audio/bin/python tools/music_detect.py <rush>.wav
```

## In the plan

On a shot or a voice entry of `plan.json`:

| Key | Effect |
| --- | --- |
| `"audio": false` | Silent shot |
| `"volume": 0.6` | Level of that clip |
| `"fade_in": 0.3`, `"fade_out": 0.5` | Fades at the clip edges, in seconds |
| `"duck": [[0, 1], [2.5, 0.3], [6, 1]]` | Volume envelope: time from the clip start, level |

Music is a voice entry with `"id": "musique"`. The lint blocks it unless the plan says you chose it: `"musique_choisie_par_le_createur": true`.

## Bringing voices and places to the same level

When a video mixes places (a car at −15 LUFS, a quiet studio at −34), every cut jumps in level. `tools/son_prepare.py` reads a `son` list in the plan and writes one WAV per voice or ambience at a measured loudness:

```json
"son": [{"fichier": "0041-voix.wav", "src": "assets/audio/0041.voix.wav",
         "filtres": "highpass=f=80", "reference": [4.35, 12.75], "lufs": -18,
         "apres": "acompressor=threshold=-24dB:ratio=3", "plafond": -6}]
```

`reference` is the passage `[in, dur]` whose loudness must equal `lufs`; `apres` is applied after the gain; `plafond` is the limiter ceiling (−6 on a voice, −12 on an ambience leave the master its room).

## The final master

`tools/finish_export.sh edits/<video> <name>` renders, then normalises the loudness in two passes and writes a report. Options, as environment variables:

| Option | Effect |
| --- | --- |
| (none) | −14 LUFS integrated, true peak −1.5 dB, loudness range 11 |
| `VOIX=1` | Voice chain before normalising: high-pass, light denoise, EQ, compressor, de-esser |
| `SON_DISCRET=1` | Ambience only, no voice: −32 LUFS, so the hiss is not pushed up |
| `CIBLE_LUFS=-16.4` | Any other target |
| `LRA=16` | Keep a hand-made mix linear instead of compressing it |
| `SON_SEUL=renders/<name>-etalonne.mp4` | Only the sound changed: keep that render's image, redo the sound (about 20 s instead of a full render) |
| `BROUILLON=1` | Draft at 15 frames per second, never shown, to look and listen |
| `PASSAGE=12,20` | Render only seconds 12 to 20, to check one moment |
| `REPRISE=1` | Reuse the last render, only redo the sound |
| `NO_OPEN=1` | Do not open the result in the HyperFrames app |

## Reports

- `tools/loudness_report.py`: loudness, dynamics, background level in the pauses, micro-silences of a render.
- `tools/cut_audio_check.py`: level jumps and breaks at every cut, free and local, run on every version.
- `tools/audio_cuts.py`: checks on the sound itself, not on Whisper's word times, that no cut falls inside a word.
