#!/usr/bin/env python3
"""Find the music in a rush, second by second, and isolate the creator's voice where music plays.

Demucs (htdemucs, Meta, MIT) splits the sound into voice, drums, bass and other. Per second we measure
the voice level, the accompaniment level (drums + bass + other) and how tonal the accompaniment is:
music holds notes (low spectral flatness), an airbrush, a compressor or a heat gun is noise (high
flatness). Output per rush: <rush>.music.json (seconds and segments), and <rush>.voix.wav (16 kHz mono,
voice only) when music was found, to transcribe instead of the original sound.

Runs in tools/.venv-audio (Python 3.13, torch): `tools/.venv-audio/bin/python tools/music_detect.py <wav>...`
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchaudio.functional as AF
from demucs.apply import apply_model
from demucs.pretrained import get_model

MODEL = "htdemucs"
OUT_RATE = 16000
FLOOR_DB = -50.0          # below this a stem is silent
MUSIC_LEVEL_DB = -38.0    # accompaniment loud enough to be heard as music
MUSIC_FLATNESS = 0.12     # tonal: notes, not noise (airbrush, compressor and heat gun sit well above)
DRUMS_LEVEL_DB = -40.0    # a beat counts as music even when the rest is noisy
VOICE_LEVEL_DB = -40.0
MIN_SEGMENT_S = 3         # shorter music islands are merged away

logger = logging.getLogger("music_detect")


def db(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9))


def flatness(x: np.ndarray, rate: int) -> float:
    """Spectral flatness between 100 Hz and 8 kHz, median over 46 ms frames (0 = pure notes, 1 = white noise)."""
    n = 2048
    frames = [x[i:i + n] for i in range(0, len(x) - n, n // 2)]
    if not frames:
        return 1.0
    spec = np.abs(np.fft.rfft(np.array(frames) * np.hanning(n), axis=1)) ** 2 + 1e-12
    freqs = np.fft.rfftfreq(n, 1 / rate)
    band = spec[:, (freqs > 100) & (freqs < 8000)]
    return float(np.median(np.exp(np.mean(np.log(band), axis=1)) / np.mean(band, axis=1)))


def separate(wav: Path, model) -> tuple[dict[str, np.ndarray], int]:
    audio, rate = sf.read(wav, dtype="float32", always_2d=True)
    x = torch.from_numpy(audio.T)
    x = AF.resample(x, rate, model.samplerate) if rate != model.samplerate else x
    x = x.repeat(2, 1) if x.shape[0] == 1 else x[:2]
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    with torch.no_grad():
        out = apply_model(model, x[None], device=device, progress=False)[0].cpu().numpy()
    return {name: out[i].mean(axis=0) for i, name in enumerate(model.sources)}, model.samplerate


def per_second(stems: dict[str, np.ndarray], rate: int) -> list[dict]:
    accomp = stems["drums"] + stems["bass"] + stems["other"]
    seconds = []
    for s in range(len(accomp) // rate):
        sl = slice(s * rate, (s + 1) * rate)
        a, d, v = db(accomp[sl]), db(stems["drums"][sl]), db(stems["vocals"][sl])
        f = flatness(accomp[sl], rate) if a > FLOOR_DB else 1.0
        music = (a > MUSIC_LEVEL_DB and f < MUSIC_FLATNESS) or d > DRUMS_LEVEL_DB
        seconds.append({"t": s, "voix_db": round(v, 1), "instru_db": round(a, 1), "batterie_db": round(d, 1),
                        "platitude": round(f, 3), "musique": bool(music), "voix": v > VOICE_LEVEL_DB})
    return seconds


def segments(seconds: list[dict]) -> list[list[int]]:
    """Music segments [start, end] in seconds; gaps and islands under MIN_SEGMENT_S are smoothed."""
    flags = [s["musique"] for s in seconds]
    runs, start = [], None
    for i, f in enumerate(flags + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            if runs and start - runs[-1][1] < MIN_SEGMENT_S:
                runs[-1][1] = i
            else:
                runs.append([start, i])
            start = None
    return [r for r in runs if r[1] - r[0] >= MIN_SEGMENT_S]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wavs", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, help="dossier de sortie (par défaut, à côté du wav)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    model = get_model(MODEL)
    model.eval()
    for wav in args.wavs:
        out = (args.out or wav.parent) / wav.stem
        stems, rate = separate(wav, model)
        seconds = per_second(stems, rate)
        music = segments(seconds)
        total = sum(b - a for a, b in music)
        Path(f"{out}.music.json").write_text(json.dumps({"source": str(wav), "modele": MODEL, "musique": music,
                                                         "secondes": seconds}, ensure_ascii=False), encoding="utf-8")
        if music:
            voice = AF.resample(torch.from_numpy(stems["vocals"]), rate, OUT_RATE).numpy()
            sf.write(f"{out}.voix.wav", voice, OUT_RATE, subtype="PCM_16")
        logger.info(f"{wav.stem} : {len(seconds)} s, musique {total} s {music if music else ''}")


if __name__ == "__main__":
    main()
