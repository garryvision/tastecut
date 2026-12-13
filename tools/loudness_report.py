#!/usr/bin/env python3
"""Sound report of a render: loudness, dynamics, level of the background in the pauses, micro-silences.

Why (research of 31 October 2026, vault « Audio documentaire et podcast - recherche »): loudnorm can switch
to dynamic mode and lift the workshop background (the compressor) by ~18 dB in the pauses, and cuts can leave
holes of 100-150 ms below -60 dB that the normalisation gain makes audible. Neither shows in the integrated LUFS.

    python3 -I tools/loudness_report.py <file.mp4> [<file2.mp4> ...] [--json]
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
from pathlib import Path

BACKGROUND_PERCENTILE = 10     # momentary loudness exceeded 90 % of the time ≈ the bed under the pauses
SILENCE_FLOOR_DB = -70         # below: digital silence (fade to black), not a pause
HOLE_NOISE_DB = -60            # a cut hole sits below this
HOLE_MIN_S = 0.05
HOLE_MAX_S = 0.5               # longer is a real silence, reported by finish_export.sh
SHORT_TERM_CEILING_OFFSET = 5  # EBU R128 s1 transposed: short-term max = target + 5 LU
TARGET_LUFS = -14

logger = logging.getLogger("loudness_report")


def run_ffmpeg(path: Path, af: str, level: str = "info") -> str:
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-v", level, "-i", str(path), "-af", af, "-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stderr


def loudness(path: Path) -> dict:
    log = run_ffmpeg(path, "ebur128=peak=true:framelog=verbose", "verbose")  # per-100 ms lines
    momentary = [float(m) for m in re.findall(r"M:\s*(-?[\d.]+)", log)]
    short_term = [float(s) for s in re.findall(r"S:\s*(-?[\d.]+)", log) if float(s) > SILENCE_FLOOR_DB]
    summary = log[log.rfind("Summary:"):]
    pick = lambda key: float(re.search(rf"{key}:\s*(-?[\d.]+)", summary).group(1))  # noqa: E731
    audible = sorted(m for m in momentary if m > SILENCE_FLOOR_DB)
    bed = audible[len(audible) * BACKGROUND_PERCENTILE // 100] if audible else None
    return {"lufs": pick("I"), "lra": pick("LRA"), "true_peak": pick("Peak"),
            "short_term_max": max(short_term) if short_term else None, "background_p10": bed}


def holes(path: Path) -> list[dict]:
    log = run_ffmpeg(path, f"silencedetect=noise={HOLE_NOISE_DB}dB:d={HOLE_MIN_S}")
    starts = [float(s) for s in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", log)
    return [{"start": round(s, 2), "duration": round(float(d), 3)}
            for s, (_, d) in zip(starts, ends) if float(d) <= HOLE_MAX_S]


def report(path: Path) -> dict:
    r = loudness(path)
    r["holes"] = holes(path)
    r["file"] = path.name
    return r


def describe(r: dict) -> str:
    bed = f"{r['background_p10']:.1f}" if r["background_p10"] is not None else "?"
    lines = [f"{r['file']} : {r['lufs']:.1f} LUFS, LRA {r['lra']:.1f} LU, crête {r['true_peak']:.1f} dBTP, "
             f"fond dans les pauses {bed} LUFS, court terme max {r['short_term_max']:.1f} LUFS"]
    ceiling = TARGET_LUFS + SHORT_TERM_CEILING_OFFSET
    if r["short_term_max"] is not None and r["short_term_max"] > ceiling:
        lines.append(f"  passage fort au-dessus de {ceiling} LUFS court terme")
    if r["holes"]:
        spots = ", ".join(f"{h['start']:.2f} s ({h['duration'] * 1000:.0f} ms)" for h in r["holes"])
        lines.append(f"  trous d'ambiance sous {HOLE_NOISE_DB} dB : {spots} (vérifier les coupes)")
    return "\n".join(lines)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    results = []
    for f in a.files:
        if not f.exists():
            raise SystemExit(f"fichier absent : {f}")
        results.append(report(f))
    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            logger.info(describe(r))


if __name__ == "__main__":
    main()
