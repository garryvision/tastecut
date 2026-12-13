#!/usr/bin/env python3
"""Accelerated select from a raw rush: one light file instead of importing minutes of 4K, no sound.

Named <rush>-<in>-<out>-x<factor>.mp4 and added to selects.json, so build_edit.py and edit_lint.py read it like
any select. In the plan: "audio": false, rate left at 1, since the speed is baked in. Run it after
import_selects.py, which rewrites the ledger. Run it under nice, alone.

    nice -n 15 python3 -I tools/timelapse_select.py <rush.MP4> 33 618 90 --project edits/<projet> [--width 3840]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

LUT = Path(__file__).resolve().parent / "templates/luts/dji-dlogm-709.cube"
RUSH = re.compile(r"_(\d{4})_D$")
FPS = 30
DEFAULT_WIDTH = 1920  # 3840 only when the result is cropped to 9:16


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("start", type=float)
    parser.add_argument("end", type=float)
    parser.add_argument("factor", type=float)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    args = parser.parse_args()
    if args.end <= args.start or args.factor <= 1:
        parser.error("invalid interval or factor")
    rush = RUSH.search(args.source.stem)
    if not rush or not args.source.is_file():
        parser.error(f"not a DJI rush: {args.source}")
    selects = args.project / "assets/selects"
    selects.mkdir(parents=True, exist_ok=True)
    name = f"{rush.group(1)}-{args.start:g}-{args.end:g}-x{args.factor:g}.mp4"
    vf = f"setpts=PTS/{args.factor:g},fps={FPS},lut3d=file='{LUT}':interp=tetrahedral,scale={args.width}:-2"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", str(args.start),
                    "-t", str(args.end - args.start), "-i", str(args.source), "-an", "-vf", vf,
                    "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", str(selects / name)], check=True)
    ledger_path = selects / "selects.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else []
    ledger = [e for e in ledger if e["asset"] != f"assets/selects/{name}"]
    ledger.append({"asset": f"assets/selects/{name}", "source": str(args.source), "in_s": args.start, "out_s": args.end,
                   "has_audio": False, "dlogm_to_709": True, "role": "accéléré", "reason": f"x{args.factor:g}"})
    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    print(name, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
