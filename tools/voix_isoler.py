#!/usr/bin/env python3
"""Isolate the voice of a select from road, wind or room noise, with Demucs (htdemucs, Meta, MIT).

The creator, 13 December 2026, on a v02: « faut absolument que tu travailles sur le son ». In the car
(07-03 0041) the road noise measured as loud as the voice (−15.2 LUFS in the pauses, −15.5 LUFS while the creator
speaks); a voice-over laid on calm images then carries the road with it. Demucs splits the sound into
vocals and the rest; this script writes both stems, 48 kHz mono WAV, the same length and timing as the input,
so a plan.json keeps its in-points when it points at the stem instead of the select:

    tools/.venv-audio/bin/python tools/voix_isoler.py edits/<projet>/assets/selects/0041-26-118.mp4
    # -> edits/<projet>/assets/audio/0041-26-118.voix.wav and 0041-26-118.reste.wav

Options: --out <folder> (default: assets/audio next to assets/selects). Mix the stems in plan.json: the voice
as a "voice" clip, the rest at a low volume where the picture shows the place it was recorded (in the car),
the place's own ambience where the voice is laid over other images. Runs one at a time through tools/heavy.py.
The stems are a starting point for the ear: Demucs is trained on music, check for a watery or metallic voice.
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchaudio.functional as AF
from demucs.apply import apply_model
from demucs.pretrained import get_model

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from heavy import heavy_lock  # noqa: E402

MODEL = "htdemucs"
OUT_RATE = 48000  # HyperFrames mixes at 48 kHz
logger = logging.getLogger("voix_isoler")


def decode(media: Path, rate: int) -> np.ndarray:
    """Stereo float32 samples of the media's first audio stream, at the model's rate."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "in.wav"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(media), "-vn",
                        "-ac", "2", "-ar", str(rate), "-c:a", "pcm_f32le", str(wav)], check=True)
        data, _ = sf.read(wav, dtype="float32", always_2d=True)
    return data.T


def separate(media: Path) -> tuple[np.ndarray, np.ndarray, int]:
    """Vocals and everything else (drums + bass + other), mono, at the model's rate."""
    model = get_model(MODEL)
    model.eval()
    x = torch.from_numpy(decode(media, model.samplerate))
    ref = x.mean(0)
    x = (x - ref.mean()) / (ref.std() + 1e-8)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    with torch.no_grad():
        out = apply_model(model, x[None], device=device, progress=False)[0]
    out = out * (ref.std() + 1e-8) + ref.mean()
    stems = {name: out[i].mean(0) for i, name in enumerate(model.sources)}
    voice = stems.pop("vocals")
    rest = sum(stems.values())
    return voice.cpu().numpy(), rest.cpu().numpy(), model.samplerate


def write(samples: np.ndarray, rate: int, path: Path) -> None:
    resampled = AF.resample(torch.from_numpy(samples)[None], rate, OUT_RATE)[0].numpy()
    sf.write(path, resampled, OUT_RATE, subtype="PCM_24")
    logger.info("%s", path)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("media", type=Path, nargs="+", help="select(s) with sound")
    parser.add_argument("--out", type=Path, help="output folder (default: assets/audio beside assets/selects)")
    args = parser.parse_args()
    with heavy_lock("voix_isoler"):
        for media in args.media:
            media = media.expanduser().resolve()
            if not media.is_file():
                parser.error(f"fichier absent : {media}")
            out = args.out or media.parent.parent / "audio"
            out.mkdir(parents=True, exist_ok=True)
            voice, rest, rate = separate(media)
            write(voice, rate, out / f"{media.stem}.voix.wav")
            write(rest, rate, out / f"{media.stem}.reste.wav")
    return 0


if __name__ == "__main__":
    sys.exit(main())
