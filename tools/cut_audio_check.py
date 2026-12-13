#!/usr/bin/env python3
"""Free local check of a montage's sound, run on every version so Codex is kept for what needs judgment.

Two measures read from the media, not from the transcripts (whose timings were wrong several times):
a clip that starts or ends while sound is still going (a clipped word), and any passage with no voice
longer than DEAD_AIR_S. Exit 1 if something is flagged.

    python3 -I tools/cut_audio_check.py edits/<projet>/plan.json
"""

from __future__ import annotations

import argparse
import array
import json
import logging
import math
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from build_edit import anchor_time, place_shots

RATE = 16000
SIDE_S = 0.05            # sound measured on each side of the cut point
FULL_DB, HIGH_DB = -44.0, -50.0  # speech; high band catches the end of « mousse », inaudible in the full band
HIGH_PASS_HZ = 2000
DEAD_AIR_S = 3.0

logger = logging.getLogger("cut_audio_check")


def level(src: Path, start: float, dur: float, high: bool) -> float:
    """RMS level in dBFS of a stretch of a media file."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(start, 0):.3f}", "-t", f"{dur:.3f}", "-i", str(src), "-vn", "-ac", "1", "-ar", str(RATE)]
    cmd += ["-af", f"highpass=f={HIGH_PASS_HZ}"] if high else []
    data = array.array("h", subprocess.run(cmd + ["-f", "s16le", "-"], capture_output=True, check=True).stdout)
    if not data:
        return -120.0
    return 20 * math.log10(max(1.0, math.sqrt(sum(x * x for x in data) / len(data))) / 32768)


def runs_through(src: Path, t: float) -> bool:
    """True if sound continues on both sides of media time t: the cut falls inside a word."""
    if t < SIDE_S:
        return False
    return any(min(level(src, t - SIDE_S, SIDE_S, high), level(src, t, SIDE_S, high)) > limit
               for high, limit in ((False, FULL_DB), (True, HIGH_DB)))


def audio_clips(plan: dict, shots: list[dict]) -> list[dict]:
    """Every clip that carries a voice, with its media in and out and its place in the timeline."""
    by_id = {s["id"]: s for s in shots}
    clips = [{"id": s["id"], "src": s["src"], "in": s["in"], "out": s["in"] + s["dur"] * s.get("rate", 1), "at": s["start"], "dur": s["dur"]}
             for s in shots if s.get("audio", True)]
    clips += [{"id": v["id"], "src": v["src"], "in": v["in"], "out": v["in"] + v["dur"], "at": anchor_time(v, by_id), "dur": v["dur"]}
              for v in plan.get("voice", []) if "ambiance" not in v["src"]]
    return sorted(clips, key=lambda c: c["at"])


def dead_air(clips: list[dict], total: float) -> list[tuple[float, float]]:
    gaps, reached = [], 0.0
    for c in clips:
        if c["at"] - reached > DEAD_AIR_S:
            gaps.append((reached, c["at"]))
        reached = max(reached, c["at"] + c["dur"])
    if total - reached > DEAD_AIR_S:
        gaps.append((reached, total))
    return gaps


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    project = args.plan.resolve().parent
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    shots = place_shots(plan["shots"])
    clips = audio_clips(plan, shots)
    flagged = [f"{c['at'] + (c['dur'] if side == 'out' else 0):6.2f} s  {c['id']} : son coupé en {'sortie' if side == 'out' else 'entrée'} (média {c[side]:.2f} s)"
               for c in clips for side in ("in", "out") if runs_through(project / c["src"], c[side])]
    total = shots[-1]["start"] + shots[-1]["dur"]
    flagged += [f"{a:6.2f} s  {b - a:.1f} s sans voix (jusqu'à {b:.2f} s) : à regarder" for a, b in dead_air(clips, total)]
    for line in flagged:
        logger.info(line)
    logger.info(f"{args.plan} : {len(clips)} clips sonores, {len(flagged)} point(s) à regarder")
    sys.exit(1 if flagged else 0)


if __name__ == "__main__":
    main()
