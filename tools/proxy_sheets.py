#!/usr/bin/env python3
"""Contact sheets of a rush from its light proxies, never from the 4K file.

One thumbnail every EVERY_S seconds (capped by MAX_FRAMES for very long rushes), plus one at each
visible change. Times in the rush go to LOG.md, one line per row of the sheet (this ffmpeg has no
drawtext). Reads `derush/<day>/proxies.json`.

    python3 -I tools/proxy_sheets.py 2026-10-28 2026-10-29 --out review/bloc-demenagement/planches
    python3 -I tools/proxy_sheets.py 2026-10-27 --rushes 0095 0096 --every 5 --out ...
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger("proxy_sheets")

ROOT = Path(__file__).resolve().parent.parent
EVERY_S = 15.0
MIN_FRAMES = 3
MAX_FRAMES = 60
SCENE_THRESHOLD = 0.3
SCENE_MIN_GAP_S = 2.0
THUMB_WIDTH = 320
COLUMNS = 6
PTS = re.compile(r"pts_time:([0-9.]+)")


def load_rushes(day: str) -> dict[str, list[dict]]:
    """Chunks of each rush of a day, in order."""
    manifest = ROOT / "derush" / day / "proxies.json"
    with manifest.open(encoding="utf-8") as handle:
        chunks = json.load(handle)
    rushes: dict[str, list[dict]] = {}
    for chunk in chunks:
        rushes.setdefault(chunk["rush"], []).append(chunk)
    return rushes


def shared_rushes(days: list[str]) -> set[str]:
    """Rush numbers found on several of these days: their files get the day in front."""
    seen: dict[str, int] = {}
    for day in days:
        with (ROOT / "derush" / day / "proxies.json").open(encoding="utf-8") as handle:
            for rush in {c["rush"] for c in json.load(handle)}:
                seen[rush] = seen.get(rush, 0) + 1
    return {rush for rush, count in seen.items() if count > 1}


def spacing(duration: float, every: float) -> float:
    return max(duration / MAX_FRAMES, min(every, duration / MIN_FRAMES))


def sample_chunk(path: Path, offset: float, interval: float, frames_dir: Path, start_index: int) -> list[float]:
    """Write the sampled frames of one chunk; return their times in the rush."""
    select = (f"isnan(prev_selected_t)+gte(t-prev_selected_t\\,{interval:.2f})"
              f"+gt(scene\\,{SCENE_THRESHOLD})*gte(t-prev_selected_t\\,{SCENE_MIN_GAP_S})")
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(path),
         "-vf", f"select='{select}',scale={THUMB_WIDTH}:-2,showinfo", "-fps_mode", "vfr", "-an",
         "-start_number", str(start_index), str(frames_dir / "%04d.jpg")],
        check=True, capture_output=True, text=True)
    return [float(t) + offset for t in PTS.findall(result.stderr)]


def contact_sheet(frames_dir: Path, sheet: Path) -> None:
    count = len(list(frames_dir.glob("*.jpg")))
    rows = -(-count // COLUMNS)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-start_number", "1",
                    "-i", str(frames_dir / "%04d.jpg"),
                    "-vf", f"pad=iw+4:ih+4:2:2:white,tile={COLUMNS}x{rows}", "-frames:v", "1", "-q:v", "4", str(sheet)],
                   check=True)


def sheet_for_rush(day: str, name: str, chunks: list[dict], every: float, out: Path) -> list[float]:
    interval = spacing(chunks[0]["rush_duration"], every)
    times: list[float] = []
    with tempfile.TemporaryDirectory() as tmp:
        frames_dir = Path(tmp)
        for chunk in chunks:
            path = ROOT / "derush" / day / "proxies" / chunk["chunk"]
            times += sample_chunk(path, chunk["offset"], interval, frames_dir, len(times) + 1)
        contact_sheet(frames_dir, out / f"{name}.jpg")
    return times


def log_lines(day: str, rush: str, duration: float, times: list[float]) -> list[str]:
    """One line of timestamps per row of the sheet."""
    rows = [times[i:i + COLUMNS] for i in range(0, len(times), COLUMNS)]
    stamps = [" ".join(f"{int(t // 60)}:{int(t % 60):02d}" for t in row) for row in rows]
    return [f"## {rush} ({day}, {duration / 60:.1f} min)", *stamps, ""]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("days", nargs="+", help="journées, ex. 2026-10-28")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rushes", nargs="*", help="limiter à ces rushs")
    parser.add_argument("--every", type=float, default=EVERY_S)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg introuvable")
    args.out.mkdir(parents=True, exist_ok=True)
    shared = shared_rushes(args.days)
    for day in args.days:
        for rush, chunks in load_rushes(day).items():
            if args.rushes and rush not in args.rushes:
                continue
            name = f"{day}-{rush}" if rush in shared else rush
            try:
                times = sheet_for_rush(day, name, chunks, args.every, args.out)
            except (subprocess.CalledProcessError, OSError) as e:
                logger.exception(f"{rush} : échec de la planche ({e})")
                continue
            duration = chunks[0]["rush_duration"]
            with (args.out / "LOG.md").open("a", encoding="utf-8") as log:
                log.write("\n".join(log_lines(day, name, duration, times)) + "\n")
            logger.info(f"{day} {rush} : {len(times)} vignettes, {duration / 60:.1f} min")


if __name__ == "__main__":
    main()
