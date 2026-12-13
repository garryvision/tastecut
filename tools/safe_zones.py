#!/usr/bin/env python3
"""Draw the Reels interface zones over 9:16 control frames (hyperframes snapshot), to see what the app hides.

Red: hidden for every viewer in the main Reels feed (header, account + description, button column).
Orange: avatars of friends' reposts (profile view, some viewers only). Yellow: side crop of the main feed.
Cyan: 3:4 profile grid. Measured on the creator's iPhone (1170×2532, screenshots of 31 October 2026 in
review/zones/iphone/). Main feed (5-fil-reels.png): full screen, scale 1.319, 96 px cropped on each side; the
profile view (1-4) fills only the height above the bottom bar (scale 1.189, 48 px cropped) and hides less.
Values are in 1080×1920 video pixels, from the stricter of the two.

    python3 -I tools/safe_zones.py <frame.png>... [--out <folder>]   # writes <frame>-zones.png
"""

from __future__ import annotations

import argparse
import logging
import subprocess
from pathlib import Path

PORTRAIT = (1080, 1920)
# (x, y, w, h, colour@opacity) on 1080×1920; "iw" = full width
ZONES = [
    (0, 0, "iw", 200, "red@0.30"),        # status bar, "Reels / Friends" header (feed: bottom at y 190)
    (0, 1502, "iw", 418, "red@0.45"),     # feed: avatar, account, Follow, description, tab bar (top at y 1502)
    (0, 1448, 610, 54, "orange@0.30"),    # profile view: reposters' avatars reach y 1448
    (870, 820, 210, 1100, "red@0.35"),    # feed: like / comment / repost / send / menu / audio (x 885-943)
    (96, 0, 3, "ih", "yellow@0.9"),       # feed side crop (96 px each side)
    (981, 0, 3, "ih", "yellow@0.9"),
    (0, 239, "iw", 3, "cyan@0.9"),        # 3:4 grid crop
    (0, 1679, "iw", 3, "cyan@0.9"),
]

logger = logging.getLogger("safe_zones")


def overlay_filter() -> str:
    return ",".join(f"drawbox=x={x}:y={y}:w={w}:h={h}:color={c}:t=fill" for x, y, w, h, c in ZONES)


def frame_size(path: Path) -> tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout
    w, h = out.strip().split(",")[:2]
    return int(w), int(h)


def draw(frame: Path, out_dir: Path | None) -> Path | None:
    if frame_size(frame) != PORTRAIT:
        logger.warning(f"{frame.name} : pas en 1080×1920, ignorée (le calque est calculé pour le 9:16)")
        return None
    dest = (out_dir or frame.parent) / f"{frame.stem}-zones.png"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(frame), "-vf", overlay_filter(),
                    str(dest)], check=True)
    return dest


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("frames", nargs="+", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
    for f in a.frames:
        if not f.exists():
            raise SystemExit(f"image absente : {f}")
        dest = draw(f, a.out)
        if dest:
            logger.info(str(dest))


if __name__ == "__main__":
    main()
