#!/usr/bin/env python3
"""Prepare the sound of a montage: each voice and ambience as a WAV at a measured loudness, before mixing.

Le créateur, 13 December 2026, on a v02: « faut absolument que tu travailles sur le son, sur les transitions
sonores, sur les niveaux sonores ». Measured that day: speech from −15 LUFS (car) to −34 LUFS (atelier), places
from −32 to −59 LUFS; played as recorded, every cut jumps in level. This script reads the "son" list of a
plan.json and writes one WAV per entry into <project>/assets/audio/mix/, 48 kHz mono, the full length of its
source so the plan keeps the select's in-points:

    "son": [{"fichier": "0041-voix-26-118.wav", "src": "assets/audio/0041-26-118.voix.wav",
             "filtres": "highpass=f=80", "reference": [4.35, 12.75], "lufs": -18}, ...]

- "filtres": an ffmpeg audio filter chain (highpass, afftdn...), applied before the measure;
- "reference": [in, dur] in the source, the passage whose integrated loudness must equal "lufs" (the speech of a
  voice, the stretch of an ambience that is used); the gain is applied to the whole file, then a limiter at −1 dBFS;
- "apres": a chain applied after the gain (a compressor on a voice), then the loudness is corrected in a second pass.
  A voice needs one: the final master (−14 LUFS, true peak −1.5 dB) leaves about 12 dB between peak and loudness,
  and the raw speech measured 17 dB that day;
- "plafond": the limiter ceiling in dBFS (default −1): −6 on a voice and −12 on an ambience leave the master its room.

Format from the name: .m4a (AAC 256k, the codec of the selects, ten times lighter) or .wav (24-bit PCM). Both play
in the desktop app and in the render (a v02, 13 December 2026: a silent app was its own mute switch).
Names: a voice keeps <rush>-voix-<start>-<end>.m4a (read by edit_lint.py for the cut checks, rule 8); an
ambience has "ambiance" in its name (not counted as speech, rules 14 and 17). Then mix in "voice" of plan.json:
volume, fades, "duck" envelopes, crossfades by overlapping clips (build_edit.py).

    python3 -I tools/son_prepare.py edits/<projet>/plan.json     # writes the WAVs, prints the measures
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

MONO = "aformat=channel_layouts=mono"  # downmix first: a stereo measure sums both channels, ~3 dB above the mono file
RATE = 48000
logger = logging.getLogger("son_prepare")


def loudness(src: Path, filters: str, start: float, dur: float) -> float:
    """Integrated loudness (EBU R128) of src[start, start + dur] after the filters."""
    chain = ",".join(part for part in (MONO, filters, "ebur128") if part)
    out = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-ss", f"{start}", "-t", f"{dur}", "-i", str(src),
                          "-vn", "-af", chain, "-f", "null", "-"], capture_output=True, text=True).stderr
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    if not found:
        raise RuntimeError(f"mesure impossible : {src}")
    return float(found[-1])


def prepare(project: Path, entry: dict) -> str:
    src = project / entry["src"]
    if not src.is_file():
        raise FileNotFoundError(src)
    filters, post = entry.get("filtres", ""), entry.get("apres", "")
    start, dur = entry["reference"]
    before = loudness(src, filters, start, dur)
    gain = entry["lufs"] - before
    dest = project / "assets/audio/mix" / entry["fichier"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    ceiling = 10 ** (entry.get("plafond", -1) / 20)  # limiter ceiling in dBFS, default −1
    correction = 0.0
    for _ in range(2):  # "apres" (a compressor) changes the loudness: measure once, correct once
        chain = ",".join(part for part in (MONO, filters, f"volume={gain:.2f}dB", post, f"volume={correction:.2f}dB",
                                           f"alimiter=limit={ceiling:.4f}:level=false:attack=2:release=40") if part)
        codec = ["-c:a", "aac", "-b:a", "256k"] if dest.suffix == ".m4a" else ["-c:a", "pcm_s24le"]
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(src), "-vn",
                        "-ar", str(RATE), "-af", chain, *codec, str(dest)], check=True)
        after = loudness(dest, "", start, dur)
        if abs(entry["lufs"] - after) < 0.3:
            break
        correction += entry["lufs"] - after
    peak = true_peak(dest, start, dur)
    return (f"{entry['fichier']:<34} {before:6.1f} → {after:6.1f} LUFS (gain {gain + correction:+.1f} dB), "
            f"crête {peak:.1f} dBTP, écart crête-sonie {peak - after:.1f} dB")


def true_peak(src: Path, start: float, dur: float) -> float:
    out = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-ss", f"{start}", "-t", f"{dur}", "-i", str(src),
                          "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    found = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", out)
    return float(found[-1]) if found else 0.0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    plan_path = args.plan.expanduser().resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    entries = plan.get("son", [])
    if not entries:
        parser.error("pas de liste \"son\" dans le plan")
    for entry in entries:
        try:
            logger.info(prepare(plan_path.parent, entry))
        except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            logger.error("%s : %s", entry.get("fichier"), exc)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
