#!/usr/bin/env python3
"""Rule 8 checked on the sound itself, not on whisper's word times.

Whisper (DTW) can place a word's start 0.1 to 0.25 s late: on Matérialiser v02 (27 April) four cuts
entered after the attack of the first word and clipped « Ma- » (the creator: « le son n'était pas très bien
coupé »). Here each cut is compared with the 16 kHz intake WAV of its rush: an entry or an exit where the
voice is clearly above the rush's noise floor is a clipped word.

Stdlib only (wave, array), so edit_lint.py keeps running with plain python3 -I.
"""

from __future__ import annotations

import array
import json
import math
import re
import wave
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOW_S = 0.025          # envelope step
PROBE_S = 0.025           # the cut is clean if the sound dips anywhere within this distance of it
ABOVE_FLOOR_DB = 20.0     # voice sits 30 to 50 dB above a quiet room; the dip between linked words, ~15 dB
FLOOR_PERCENTILE = 0.10
LOCAL_S = 2.0             # floor measured around each cut: a running compressor raises it for minutes
# Limit: voice under a loud compressor (less than 20 dB above it) is not checked.
VOICE_NAME = re.compile(r"^(\d{4})-voix-(\d+(?:\.\d+)?)-")


@lru_cache(maxsize=None)
def envelope(wav_path: str) -> tuple[list[float], float]:
    """dB per WINDOW_S window, and the rush's noise floor (10th percentile)."""
    with wave.open(wav_path, "rb") as handle:
        rate, width, channels = handle.getframerate(), handle.getsampwidth(), handle.getnchannels()
        if width != 2:
            raise ValueError(f"{wav_path} : PCM 16 bits attendu")
        samples = array.array("h", handle.readframes(handle.getnframes()))
    step = int(rate * WINDOW_S) * channels
    levels = []
    for i in range(0, len(samples) - step, step):
        chunk = samples[i:i + step]
        rms = math.sqrt(sum(v * v for v in chunk) / len(chunk)) / 32768
        levels.append(20 * math.log10(rms + 1e-9))
    floor = sorted(levels)[int(len(levels) * FLOOR_PERCENTILE)] if levels else -90.0
    return levels, floor


def wav_for(words_dir: Path, rush: str) -> Path | None:
    words = words_dir / f"{rush}.json"
    if not words.exists():
        return None
    source = json.loads(words.read_text(encoding="utf-8")).get("source")
    path = (ROOT / source) if source else None
    return path if path and path.exists() else None


def continuous(levels: list[float], floor: float, cut: float) -> bool:
    """Sound stays above the floor on both sides of the cut, with no dip: the cut falls inside a word.
    The short dip between two linked words (« ça. Les ») is enough for a clean cut."""
    window = levels[max(0, int((cut - PROBE_S) / WINDOW_S)):int((cut + PROBE_S) / WINDOW_S) + 1]
    around = sorted(levels[max(0, int((cut - LOCAL_S) / WINDOW_S)):int((cut + LOCAL_S) / WINDOW_S)])
    local = around[int(len(around) * FLOOR_PERCENTILE)] if around else floor
    return len(window) > 1 and min(window) > max(floor, local) + ABOVE_FLOOR_DB


def check_span(label: str, wav: Path, src_in: float, src_out: float, out: list[tuple]) -> None:
    levels, floor = envelope(str(wav))
    if src_in > PROBE_S and continuous(levels, floor, src_in):
        out.append(("ERREUR", 8, f"{label} : l'entrée ({src_in:.2f} s) tombe dans un son, mot rogné probable "
                                 "(mesuré au son ; reculer l'entrée jusqu'au silence)"))
    if continuous(levels, floor, src_out):
        out.append(("ERREUR", 8, f"{label} : la sortie ({src_out:.2f} s) coupe un son en cours "
                                 "(mesuré au son ; avancer la sortie jusqu'au silence)"))


def voice_source(src: str, offset: float) -> tuple[str, float] | None:
    match = VOICE_NAME.match(Path(src).name)
    return (match.group(1), float(match.group(2)) + offset) if match else None
