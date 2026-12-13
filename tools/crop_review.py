#!/usr/bin/env python3
"""Show what a vertical 9:16 crop keeps from a horizontal shot, before cutting anything.

Samples the shot at a fixed interval, darkens what the crop would drop and outlines the kept
window, then tiles the samples into one contact sheet. Look for a face, a work or a drawing
cut by the white frame (rule 13 of the montage process).
"""

from __future__ import annotations

import argparse
import logging
import math
import subprocess
from pathlib import Path

ASPECT = 9 / 16
EVERY_S = 1.0
THUMB_W = 480
COLUMNS = 6
DIM = "black@0.6"
OUTLINE_PX = 6

logger = logging.getLogger("crop_review")


def crop_x(width: int, height: int, center: float) -> int:
    """Left edge of the 9:16 window centred on `center` (0 = left edge, 1 = right edge), kept inside the frame."""
    win = round(height * ASPECT)
    return max(0, min(width - win, round(center * width - win / 2)))


def probe_size(video: Path) -> tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True).stdout
    width, height = (int(v) for v in out.strip().splitlines()[0].split(",")[:2])
    return width, height


def build_filter(x0: int, win: int, count: int) -> str:
    rows = math.ceil(count / COLUMNS)
    return (f"fps=1/{EVERY_S},"
            f"drawbox=x=0:y=0:w={x0}:h=ih:color={DIM}:t=fill,"
            f"drawbox=x={x0 + win}:y=0:w=iw:h=ih:color={DIM}:t=fill,"
            f"drawbox=x={x0}:y=0:w={win}:h=ih:color=white:t={OUTLINE_PX},"
            f"scale={THUMB_W}:-2,tile={COLUMNS}x{rows}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--start", type=float, default=0.0, help="seconds into the video")
    parser.add_argument("--dur", type=float, required=True, help="length of the shot, seconds")
    parser.add_argument("--center", type=float, default=0.5, help="horizontal centre of the crop, 0 to 1")
    parser.add_argument("--out", type=Path, required=True, help="contact sheet (.jpg)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    width, height = probe_size(args.video)
    win = round(height * ASPECT)
    x0 = crop_x(width, height, args.center)
    count = math.ceil(args.dur / EVERY_S)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(args.start), "-t", str(args.dur), "-i", str(args.video),
                    "-vf", build_filter(x0, win, count), "-frames:v", "1", str(args.out)], check=True)
    stamps = " · ".join(f"{i + 1}={args.start + i * EVERY_S:g}s" for i in range(count))
    logger.info(f"{args.out} : fenêtre {win}×{height} à x={x0} sur {width}×{height} (ffmpeg crop={win}:{height}:{x0}:0)")
    logger.info(stamps)


if __name__ == "__main__":
    main()
