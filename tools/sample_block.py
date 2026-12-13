#!/usr/bin/env python3
"""Sample rushes in proportion to their length, plus visible changes, for logging.

One contact sheet and one timestamp list per rush. Originals are only read.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
from pathlib import Path

EVERY_S = 15.0          # target spacing between samples
MIN_FRAMES = 3          # even a short rush gets a start, middle and end
MAX_FRAMES = 40         # cap for very long rushes
SCENE_THRESHOLD = 0.3   # ffmpeg scene score that counts as a visible change
SCENE_MIN_GAP_S = 2.0   # avoid bursts of near-identical change frames
THUMB_WIDTH = 320
SHEET_COLUMNS = 6

logger = logging.getLogger("sample_block")


def probe_duration(source: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(source)],
                         check=True, capture_output=True, text=True).stdout
    return float(json.loads(out)["format"]["duration"])


def sample_interval(duration: float) -> float:
    """Spacing that keeps the frame count between MIN_FRAMES and MAX_FRAMES."""
    return max(duration / MAX_FRAMES, min(EVERY_S, duration / MIN_FRAMES))


def extract(source: Path, target: Path, interval: float) -> list[float]:
    """Write thumbnails of keyframes picked by time spacing or scene change; return their times."""
    target.mkdir(parents=True, exist_ok=True)
    select = (f"isnan(prev_selected_t)+gte(t-prev_selected_t\\,{interval:.2f})"
              f"+gt(scene\\,{SCENE_THRESHOLD})*gte(t-prev_selected_t\\,{SCENE_MIN_GAP_S})")
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-skip_frame", "nokey", "-i", str(source),
         "-vf", f"select='{select}',scale={THUMB_WIDTH}:-2,showinfo", "-fps_mode", "vfr", "-an",
         str(target / "%03d.jpg")],
        check=True, capture_output=True, text=True)
    return [float(t) for t in re.findall(r"pts_time:([0-9.]+)", result.stderr)]


def contact_sheet(frames_dir: Path, sheet: Path) -> None:
    count = len(list(frames_dir.glob("*.jpg")))
    rows = -(-count // SHEET_COLUMNS)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-start_number", "1",
                    "-i", str(frames_dir / "%03d.jpg"),
                    "-vf", f"pad=iw+6:ih+6:3:3:white,tile={SHEET_COLUMNS}x{rows}", "-frames:v", "1", str(sheet)],
                   check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rushes", nargs="+", type=Path, help="video files to sample")
    parser.add_argument("--out", type=Path, required=True, help="derived output folder outside the source")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    lines = ["# Log du bloc", "", "Vignettes lues en ligne, de gauche à droite, 6 par ligne.", ""]
    for source in args.rushes:
        try:
            duration = probe_duration(source)
            interval = sample_interval(duration)
            frames_dir = args.out / source.stem
            times = extract(source, frames_dir, interval)
            sheet = args.out / f"{source.stem}.jpg"
            contact_sheet(frames_dir, sheet)
        except (subprocess.CalledProcessError, KeyError, ValueError) as e:
            logger.exception(f"{source.name}: échec de l'échantillonnage ({e})")
            continue
        stamps = " · ".join(f"{i}={t:.0f}s" for i, t in enumerate(times, 1))
        lines += [f"## {source.name} ({duration:.0f} s, {len(times)} vignettes)", "",
                  f"Planche : `{sheet.name}`", "", stamps, "", "Log : ", ""]
        logger.info(f"{source.name}: {len(times)} vignettes, intervalle {interval:.1f} s")
    (args.out / "LOG.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
