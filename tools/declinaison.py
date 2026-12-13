#!/usr/bin/env python3
"""Turn a landscape plan.json into its portrait (9:16) declension, cropped from the 4K rushes.

For every shot: a crop-review contact sheet (what the 9:16 window keeps, one frame per second),
then a vertical select cut from the raw 4K rush with that window, so nothing is upscaled from 1080p.
The crop centre of a shot is `crop` in the landscape plan (0 = left edge, 1 = right edge), else the proposal
`crop_propose` written by crop_propose.py --write, else 0.5.
Look at the sheets before rendering: no face, work or drawing may be cut (rule 13). A shot whose work is wider than
the 9:16 window gets "fit": "entier" in the source plan: its 16:9 select is kept and shown whole, black above and below.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from build_edit import SELECT_NAME
from import_selects import DLOGM_LUT
from crop_review import ASPECT, EVERY_S, build_filter, crop_x, probe_size
from heavy import heavy_lock  # one heavy step at a time on the Mac

DEFAULT_CENTER = 0.5
OUT_W, OUT_H = 1080, 1920
VIDEO_BITRATE = "12M"

logger = logging.getLogger("declinaison")


def raw_rush(raw_dir: Path, rush: str) -> Path:
    found = sorted(raw_dir.glob(f"*_{rush}_D.MP4"))
    if not found:
        raise FileNotFoundError(f"rush {rush} introuvable dans {raw_dir}")
    return found[0]


def select_range(src: str) -> tuple[str, float, float]:
    """Rush, source start and source end of a select, from its name <rush>-<start>-<end>.mp4."""
    name = Path(src).stem
    m = SELECT_NAME.match(name + "-")
    rush, start = m.group(1), float(m.group(2))
    end = float(name.split("-")[2])
    return rush, start, end


def review_sheet(raw: Path, shot: dict, start: float, center: float, out: Path) -> None:
    """Crop review limited to the part of the shot that is actually used."""
    width, height = probe_size(raw)
    used = shot["dur"] * shot.get("rate", 1)
    count = max(1, math.ceil(used / EVERY_S))
    win = round(height * ASPECT)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start + shot['in']:.3f}", "-t", f"{used:.3f}", "-i", str(raw),
                    "-vf", build_filter(crop_x(width, height, center), win, count), "-frames:v", "1", str(out)], check=True)


def vertical_select(raw: Path, start: float, end: float, center: float, out: Path, dlogm: bool,
                    zoom: float = 1.0, center_y: float = 0.5) -> None:
    if out.exists():
        return
    width, height = probe_size(raw)
    # zoom > 1 crops a smaller window (e.g. a filmed screen whose content fills only part of the frame)
    win_h = round(height / zoom) // 2 * 2
    win = round(win_h * ASPECT) // 2 * 2
    x0 = max(0, min(width - win, round(center * width - win / 2)))
    y0 = max(0, min(height - win_h, round(center_y * height - win_h / 2)))
    crop = f"crop={win}:{win_h}:{x0}:{y0},scale={OUT_W}:{OUT_H}"
    if dlogm:  # D-Log M to Rec.709 before anything else, as in import_selects.py --dlogm
        crop = f"lut3d=file='{DLOGM_LUT}':interp=tetrahedral,{crop}"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:g}", "-t", f"{end - start:g}", "-i", str(raw),
                    "-map", "0:v:0", "-map", "0:a:0?", "-vf", crop, "-c:v", "libx264", "-preset", "medium", "-b:v", VIDEO_BITRATE,
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-b:a", "192k", str(out)], check=True)


def keep_whole(shot: dict, source: Path, project: Path, ledger: list[dict]) -> dict:
    """A shot marked "fit": "entier" keeps its 16:9 select, shown whole in the 9:16 frame (rule 2)."""
    src = source / shot["src"]
    dest = project / "assets/selects" / src.name
    if not dest.exists():
        try:
            os.link(src, dest)  # same disk: no copy of a 4K file
        except OSError:
            shutil.copy2(src, dest)
    ledger.append({"asset": f"assets/selects/{src.name}", "source": str(src), "fit": "entier"})
    logger.info(f"  {shot['id']} : 16:9 entier, {src.name}")
    return {**shot, "src": f"assets/selects/{src.name}"}


def decline_shot(shot: dict, raw_dir: Path, project: Path, dlogm: bool, ledger: list[dict]) -> dict:
    rush, start, end = select_range(shot["src"])
    center = shot.get("crop", shot.get("crop_propose", DEFAULT_CENTER))  # chosen crop, else crop_propose.py, else centre
    raw = raw_rush(raw_dir, rush)
    zoom, center_y = shot.get("zoom_9x16", shot.get("zoom", 1.0)), shot.get("crop_y", 0.5)  # zoom_9x16: own zoom for the vertical
    if isinstance(zoom, dict):  # build_edit.py form {"scale", "x", "y"}: the 9:16 crop centre replaces x
        zoom, center_y = float(zoom.get("scale", 1.0)), float(zoom.get("y", center_y))
    zoom_tag = f"-z{round(zoom * 100)}y{round(center_y * 100)}" if zoom != 1.0 else ""
    name = f"{rush}-{start:g}-{end:g}-v{round(center * 100):02d}{zoom_tag}{'-709' if dlogm else ''}.mp4"
    vertical_select(raw, start, end, center, project / "assets/selects" / name, dlogm, zoom, center_y)
    ledger.append({"asset": f"assets/selects/{name}", "source": str(raw), "in_s": start, "out_s": end,
                   "crop_center": center, "dlogm_to_709": dlogm})
    review_sheet(raw, shot, start, center, project / "review" / f"recadrage-{shot['id']}.jpg")
    logger.info(f"  {shot['id']} : centre {center:g}, {name}")
    kept = {k: v for k, v in shot.items() if k not in ("zoom", "zoom_9x16", "crop_y")}  # already applied in the vertical select
    return {**kept, "src": f"assets/selects/{name}"}


def copy_other_assets(plan: dict, source: Path, project: Path) -> None:
    """Voice-over files and anything that is not a shot are reused as they are."""
    for item in plan.get("voice", []):
        dest = project / item["src"]
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / item["src"], dest)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="plan.json horizontal")
    parser.add_argument("--raw", type=Path, required=True, help="dossier des rushs 4K du jour (01_RAW/AAAA/MM/MM_JJ)")
    parser.add_argument("--out", type=Path, required=True, help="dossier du projet vertical à créer")
    parser.add_argument("--dlogm", action="store_true",
                        help="rushs D-Log M (Osmo Pocket 3) : conversion Rec.709 par le LUT officiel DJI à la coupe")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with heavy_lock("declinaison"):
        decline(args)


def decline(args: argparse.Namespace) -> None:
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    project = args.out.resolve()
    (project / "assets/selects").mkdir(parents=True, exist_ok=True)
    (project / "review").mkdir(exist_ok=True)
    logger.info(f"Déclinaison verticale de {args.plan} :")
    ledger: list[dict] = []
    source = args.plan.resolve().parent
    shots = [keep_whole(s, source, project, ledger) if s.get("fit") == "entier"
             else decline_shot(s, args.raw, project, args.dlogm, ledger) for s in plan["shots"]]
    unique = {e["asset"]: e for e in ledger}
    (project / "assets/selects/selects.json").write_text(json.dumps(list(unique.values()), ensure_ascii=False, indent=2),
                                                         encoding="utf-8")
    copy_other_assets(plan, args.plan.resolve().parent, project)
    vertical = {**plan, "format": "portrait", "shots": shots, "title": plan.get("title", "") + " (déclinaison 9:16)"}
    (project / "plan.json").write_text(json.dumps(vertical, ensure_ascii=False, indent=1), encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parent / "build_edit.py"), str(project / "plan.json")], check=True)
    logger.info(f"Planches de recadrage à regarder avant rendu : {project / 'review'}")


if __name__ == "__main__":
    main()
