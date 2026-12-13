#!/usr/bin/env python3
"""Propose the fixed 9:16 crop of each shot of a landscape plan.json, from where the picture moves and holds detail.

Method without a model, after github.com/louisedesadeleer/clipify (MIT; research of 12 December 2026): frame
differences measure where the motion is (hands, tool, a person walking), the image gradient measures where the detail
is (the work, a drawing, a texture), column by column; the 9:16 window that keeps most of both gives the centre.
The share of motion the window keeps says whether the shot can be vertical at all: an action wider than 9:16 is lost
whatever the crop (rule 13, and the rejected crop of 22 September 2026).

Measured on 12 December 2026 against the 69 vertical crops chosen in validated declensions (centre read in the
select names -vNN): mean gap 0.085, 71 % within 0.1, 82 % within 0.15; the largest gaps are shots left at the default
0.5 and talking shots, where the face matters and no face is detected here. Hand-held shake is removed (the motion
shared by every column), which cut false « wider than 9:16 » alerts from 11 to 2 on 23 shots.

A proposal, never a choice: look at the sheets (--sheets) before declinaison.py, which uses `crop` when it is set,
else `crop_propose`, else the centre.

    python3 -I tools/crop_propose.py edits/<projet>/plan.json              # table of proposals
    python3 -I tools/crop_propose.py edits/<projet>/plan.json --sheets     # + review/recadrage-propose-<plan>.jpg
    python3 -I tools/crop_propose.py edits/<projet>/plan.json --write      # + "crop_propose" on each shot of the plan
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from crop_review import ASPECT, EVERY_S, build_filter, crop_x, probe_size
from opening_check import gray_frames

DETAIL_WEIGHT = 0.3      # share of the score given to detail; motion leads, detail decides still shots
STILL_MOTION = 1.0       # mean frame difference (0-255) under which a shot counts as still: detail alone decides
KEEP_WARN = 0.5          # a window keeping less than half of the motion: the action is wider than 9:16
MAX_ANALYSIS_S = 12.0    # longer shots are sampled on their first seconds only
CENTER_STEP = 0.01

logger = logging.getLogger("crop_propose")


def column_profiles(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Local motion and detail per column, each summing to 1, and the mean motion of the shot."""
    diffs = np.abs(np.diff(frames, axis=0)) if len(frames) > 1 else np.zeros_like(frames)
    per_column = diffs.mean(axis=1)  # (time, columns)
    # a hand-held camera moves every column at once: remove that shared part, keep the local motion
    motion = np.clip(per_column - np.median(per_column, axis=1, keepdims=True), 0, None).mean(axis=0)
    detail = np.abs(np.diff(frames, axis=2)).mean(axis=(0, 1))
    detail = np.append(detail, detail[-1])
    level = float(diffs.mean())
    return motion / max(motion.sum(), 1e-9), detail / max(detail.sum(), 1e-9), level


def best_window(score: np.ndarray, win: int) -> int:
    """Left column of the window of `win` columns that holds the largest share of the score."""
    sums = np.convolve(score, np.ones(win), mode="valid")
    return int(np.argmax(sums))


def propose(project: Path, shot: dict) -> dict:
    """Proposed crop centre (0 = left, 1 = right) of one shot, the share of motion it keeps, and what decided."""
    used = min(shot["dur"] * shot.get("rate", 1), MAX_ANALYSIS_S)
    frames = gray_frames(project / shot["src"], shot["in"], used)
    width = frames.shape[2]
    win = min(width, max(1, round(frames.shape[1] * ASPECT)))
    motion, detail, level = column_profiles(frames)
    still = level < STILL_MOTION
    score = detail if still else motion + DETAIL_WEIGHT * detail
    left = best_window(score, win)
    center = round((left + win / 2) / width / CENTER_STEP) * CENTER_STEP
    return {"id": shot["id"], "actuel": shot.get("crop"), "propose": round(center, 2),
            "mouvement_garde": round(float(motion[left:left + win].sum()), 2), "decide": "détail" if still else "mouvement"}


def sheet(project: Path, shot: dict, center: float) -> Path:
    """Contact sheet of what the proposed window keeps, as crop_review.py draws it."""
    video = project / shot["src"]
    width, height = probe_size(video)
    used = shot["dur"] * shot.get("rate", 1)
    out = project / "review" / f"recadrage-propose-{shot['id']}.jpg"
    out.parent.mkdir(exist_ok=True)
    count = max(1, math.ceil(used / EVERY_S))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{shot['in']:.3f}", "-t", f"{used:.3f}", "-i", str(video),
                    "-vf", build_filter(crop_x(width, height, center), round(height * ASPECT), count), "-frames:v", "1", str(out)],
                   check=True)
    return out


def reading(row: dict) -> str:
    if row["mouvement_garde"] < KEEP_WARN and row["decide"] == "mouvement":
        return "action plus large que le 9:16 : plan à éviter en vertical, ou cadre à la main"
    if row["actuel"] is not None and abs(row["actuel"] - row["propose"]) > 0.1:
        return "écart avec le cadre choisi : regarder la planche"
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("plan", type=Path, help="plan.json horizontal")
    parser.add_argument("--sheets", action="store_true", help="planche de recadrage au centre proposé, par plan")
    parser.add_argument("--write", action="store_true", help='écrire "crop_propose" dans chaque plan (ne touche pas à "crop")')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    project = args.plan.resolve().parent
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    if plan.get("format") == "portrait":
        logger.error("plan déjà vertical : donner le plan.json horizontal")
        sys.exit(1)
    logger.info("| Plan | Cadre choisi | Proposé | Mouvement gardé | Décidé par | Lecture |\n| --- | --- | --- | --- | --- | --- |")
    for shot in plan["shots"]:
        try:
            row = propose(project, shot)
        except (OSError, subprocess.CalledProcessError, ValueError) as e:
            logger.error(f"| {shot['id']} | mesure impossible : {e} |")
            continue
        logger.info(f"| {row['id']} | {row['actuel'] if row['actuel'] is not None else '—'} | {row['propose']} | "
                    f"{row['mouvement_garde']:.0%} | {row['decide']} | {reading(row)} |")
        shot["crop_propose"] = row["propose"]
        if args.sheets:
            logger.info(f"  planche : {sheet(project, shot, row['propose'])}")
    if args.write:
        args.plan.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        logger.info(f"crop_propose écrit dans {args.plan}")


if __name__ == "__main__":
    main()
