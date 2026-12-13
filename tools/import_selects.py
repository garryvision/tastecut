#!/usr/bin/env python3
"""Render reviewed source intervals into editable HyperFrames project assets."""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from heavy import heavy_lock  # noqa: E402  one heavy step at a time on the Mac

DJI_RUSH = re.compile(r"_(\d{4})_D$")  # DJI_20260427121749_0002_D -> 0002
OTHER_RUSH = re.compile(r"(\d{4})\D*$")  # IMG_8111 -> 8111, GX010758 -> 0758
DLOGM_LUT = Path(__file__).resolve().parent / "templates/luts/dji-dlogm-709.cube"  # official DJI Osmo Pocket 3 LUT


def rush_id(stem: str) -> str:
    """Four-digit rush number read by build_edit.py, edit_lint.py, faits.py and stability.py (13 December 2026).

    DJI_20260427121749_0002_D -> 0002; other cameras: the last four digits ending the name (IMG_8111 -> 8111,
    GX010758 -> 0758); otherwise a stable number from the name. Name the word timestamps words/<rush>.json.
    """
    found = DJI_RUSH.search(stem) or OTHER_RUSH.search(stem)
    return found.group(1) if found else f"{zlib.crc32(stem.encode('utf-8')) % 10000:04d}"


def command(args: list[str]) -> str:
    result = subprocess.run(args, text=True, capture_output=True, check=True)
    return result.stdout


def main() -> int:
    with heavy_lock("import_selects"):
        return import_selects()


def import_selects() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("selection", type=Path, help="reviewed selection.csv from day_intake.py")
    parser.add_argument("--project", type=Path, required=True, help="HyperFrames project directory")
    parser.add_argument("--dlogm", action="store_true",
                        help="sources filmed in D-Log M (Osmo Pocket 3): convert to Rec.709 with the official DJI LUT, "
                             "before any grade (the look of build_edit.py expects Rec.709)")
    args = parser.parse_args()
    project = args.project.expanduser().resolve()
    selection = args.selection.expanduser().resolve()
    if not (project / "hyperframes.json").exists():
        parser.error("--project does not look like a HyperFrames project")
    if not selection.is_file():
        parser.error(f"missing selection file: {selection}")
    with selection.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    chosen = [row for row in rows if row.get("decision", "").strip().casefold() in {"retenu", "selected", "select"}]
    if not chosen:
        parser.error("no rows have decision=retenu")
    out = project / "assets" / "selects"
    out.mkdir(parents=True, exist_ok=True)
    ledger = []
    for index, row in enumerate(chosen, 1):
        source = Path(row["source"]).expanduser().resolve()
        if not source.is_file():
            parser.error(f"source missing: {source}")
        try:
            start = float(row["in_s"])
            end = float(row["out_s"])
        except ValueError:
            parser.error(f"row {index}: fill in_s and out_s")
        if start < 0 or end <= start:
            parser.error(f"row {index}: invalid interval {start}–{end}")
        info = json.loads(command(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(source)]))
        video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
        if not video:
            parser.error(f"no video stream: {source}")
        duration = float(info["format"].get("duration", 0))
        if duration and end > duration + 0.1:
            parser.error(f"row {index}: out_s after source duration ({duration:.2f}s)")
        has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
        rush = rush_id(source.stem)  # the convention read by build_edit.py and edit_lint.py: <rush>-<start>-<end>.mp4
        dest = out / f"{rush}-{start:g}-{end:g}.mp4"
        ffmpeg = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", str(start), "-i", str(source),
                  "-t", str(end - start), "-map", "0:v:0"]
        if has_audio:
            ffmpeg += ["-map", "0:a:0", "-c:a", "aac", "-b:a", "160k"]
        # A 9:16 crop of a 1080 px wide landscape proxy contains only ~342 px.
        # Keep up to UHD width so the portrait reframing remains sharp at 1080 px.
        filters = []
        if args.dlogm:
            filters.append(f"lut3d=file='{DLOGM_LUT}':interp=tetrahedral")
        if int(video["width"]) > 3840:
            filters.append("scale=3840:-2")
        if filters:
            ffmpeg += ["-vf", ",".join(filters)]
        ffmpeg += ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", str(dest)]
        try:
            command(ffmpeg)
        except subprocess.CalledProcessError as exc:
            parser.error(f"ffmpeg failed for {source}: {exc.stderr[-500:]}")
        ledger.append({"asset": str(dest.relative_to(project)), "source": str(source), "in_s": start, "out_s": end,
                       "has_audio": has_audio, "dlogm_to_709": args.dlogm, "role": row.get("role", ""), "reason": row.get("raison", "")})
        print(f"[{index}/{len(chosen)}] {dest.name}", flush=True)
    (out / "selects.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Provenance : {out / 'selects.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
