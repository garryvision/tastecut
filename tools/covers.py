#!/usr/bin/env python3
"""Reel covers from a spec: four covers per Reel, one second each, exported as 1080 × 1920 PNGs.

Spec (covers.json in the covers project): {"rushs": <raw day folder>, "ligne": "day one",
"reels": {<reel>: {"plan": <plan.json of the Reel>, "covers": [{"rush": "0012", "t": 189.33, "x": 0.45,
"titre": "your title", "top": 1300, "align": "left", "size": 120, "star": true}]}}}.
A cover takes either "rush" (raw D-Log M 4K frame, DJI LUT, cropped to 9:16 around x) or "src" (a finished
vertical frame, no LUT). The grade is the Reel's own plan grade (build_edit.grading_attr), so cover and video
match. Charter « Couverture du Reel »: cream title, IBM Plex Mono line, text inside y 240 → 1680.

Usage: covers.py <project> [--export]. --export snapshots every cover into renders/ and builds one
side-by-side « CHOIX » sheet per Reel.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from build_edit import grading_attr  # noqa: E402

LUT = TOOLS / "templates/luts/dji-dlogm-709.cube"
WIDTH, HEIGHT = 1080, 1920
SRC_W, SRC_H = 3840, 2160
SAFE_TOP, SAFE_BOTTOM = 240, 1680  # 3:4 zone kept by the profile grid
LIGNE_GAP = 62  # monospace line sits above the title

logger = logging.getLogger("covers")

HEAD = """<!DOCTYPE html>
<html lang="fr" data-resolution="portrait">
  <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=1080, height=1920">
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
    <style>
      /* Généré par tools/covers.py depuis covers.json : modifier la spécification, pas ce fichier. */
      @font-face { font-family: "Helvetica Neue Bold Local"; src: local("Helvetica Neue Bold"), local("HelveticaNeue-Bold"); font-weight: 700; }
      :root { --creme: #fbf8d5; }
      * { margin: 0; padding: 0; box-sizing: border-box; }
      html, body { margin: 0; width: 1080px; height: 1920px; overflow: hidden; background: #000; }
      #root { width: 100%; height: 100%; position: relative; }
      .cover { position: absolute; inset: 0; }
      .photo { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
      .titre { position: absolute; left: 64px; right: 64px; font-family: "Helvetica Neue Bold Local", "Helvetica Neue", sans-serif;
               font-weight: 700; color: var(--creme); letter-spacing: -0.045em; line-height: 0.92; text-shadow: 0 2px 14px rgba(0, 0, 0, 0.35); }
      .titre.encre, .ligne.encre { color: #1d1b16; text-shadow: none; }  /* fonds clairs (mycélium, papier) : le crème ne s'y lit pas */
      .ligne { position: absolute; left: 68px; right: 68px; font-family: "IBM Plex Mono", monospace; font-size: 40px; letter-spacing: 0.06em;
               color: var(--creme); text-shadow: 0 1px 8px rgba(0, 0, 0, 0.45); }
    </style>
  </head>
  <body>
"""


def extract(cover: dict, rushs: Path, out: Path) -> None:
    """1080 × 1920 still: raw 4K frame through the DJI LUT, 9:16 crop centred on x; or a finished vertical frame."""
    if "src" in cover:
        cmd = ["-ss", str(cover["t"]), "-i", cover["src"], "-vf", f"scale={WIDTH}:{HEIGHT}"]
    else:
        crop_w = round(SRC_H * WIDTH / HEIGHT)
        left = min(max(round(cover["x"] * SRC_W - crop_w / 2), 0), SRC_W - crop_w)
        raw = next(rushs.glob(f"*_{cover['rush']}_D.MP4"))
        cmd = ["-ss", str(cover["t"]), "-i", str(raw),
               "-vf", f"lut3d='{LUT}',crop={crop_w}:{SRC_H}:{left}:0,scale={WIDTH}:{HEIGHT}:flags=lanczos"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *cmd, "-frames:v", "1", "-q:v", "1", str(out)], check=True)


def cover_div(cid: str, index: int, cover: dict, grade: str, ligne: str) -> str:
    top, size, align = cover["top"], cover.get("size", 120), cover.get("align", "left")
    bottom = top + size * 0.92 * cover["titre"].count("\n") + size
    if top - LIGNE_GAP < SAFE_TOP or bottom > SAFE_BOTTOM:
        logger.warning("%s : texte hors de la zone 3:4 (y %d → %d)", cid, SAFE_TOP, SAFE_BOTTOM)
    titre = html.escape(cover["titre"]).replace("\n", "<br>")
    style = f"text-align: {align};"
    encre = " encre" if cover.get("encre") else ""
    return (f'      <div id="{cid}" class="clip cover" data-start="{index}" data-duration="1" data-track-index="0">\n'
            f'        <img {grade} class="photo" src="assets/images/{cid}.jpg" alt="{html.escape(cover.get("alt", cover["titre"]))}">\n'
            f'        <div class="ligne{encre}" style="{style} top: {top - LIGNE_GAP}px;">{html.escape(ligne)}</div>\n'
            f'        <div class="titre{encre}" style="{style} top: {top}px; font-size: {size}px;">{titre}</div>\n'
            f'      </div>\n')


def build(project: Path, spec: dict) -> list[str]:
    images = project / "assets/images"
    images.mkdir(parents=True, exist_ok=True)
    luts = project / "assets/luts"
    if not luts.exists():
        shutil.copytree(TOOLS / "templates/luts", luts)
    ids, divs = [], []
    for reel, entry in spec["reels"].items():
        plan = json.loads(Path(entry["plan"]).read_text(encoding="utf-8"))
        grade = grading_attr(plan.get("grade", {}))
        for n, cover in enumerate(entry["covers"], start=1):
            cid = f"{reel}-{n}"
            image = images / f"{cid}.jpg"
            if not image.exists() or cover.get("refresh"):
                extract(cover, Path(cover.get("rushs", spec["rushs"])), image)
            divs.append(cover_div(cid, len(ids), cover, "" if "src" in cover else grade, entry.get("ligne", spec["ligne"])))
            ids.append(cid)
    total = len(ids)
    body = (f'    <div id="root" data-composition-id="main" data-start="0" data-duration="{total}" '
            f'data-width="{WIDTH}" data-height="{HEIGHT}">\n' + "".join(divs) + "    </div>\n")
    script = ('    <script>\n      window.__timelines = window.__timelines || {};\n'
              f'      window.__timelines["main"] = gsap.timeline({{ paused: true }}).set({{}}, {{}}, {total});\n'
              '    </script>\n  </body>\n</html>\n')
    (project / "index.html").write_text(HEAD + body + script, encoding="utf-8")
    logger.info("%d couvertures écrites dans %s", total, project / "index.html")
    return ids


def export(project: Path, spec: dict, ids: list[str]) -> None:
    """Snapshot each cover at its half second, then one « CHOIX » sheet of four per Reel."""
    shots = project / ".hyperframes/covers"
    times = ",".join(f"{i + 0.5}" for i in range(len(ids)))
    subprocess.run(["npx", "hyperframes", "snapshot", str(project), "--at", times, "--no-end", "--keep", "-o", str(shots)],
                   check=True, capture_output=True)
    renders = project / "renders"
    renders.mkdir(exist_ok=True)
    for i, cid in enumerate(ids):
        shutil.copy(shots / f"at-{i + 0.5:g}s.png", renders / f"couverture-{cid}.png")
    for reel, entry in spec["reels"].items():
        pngs = [renders / f"couverture-{reel}-{n}.png" for n in range(1, len(entry["covers"]) + 1)]
        ins = [arg for p in pngs for arg in ("-i", str(p))]
        filt = "".join(f"[{i}:v]scale=540:960,pad=556:960:8:0:white[c{i}];" for i in range(len(pngs)))
        if len(pngs) > 1:
            filt += "".join(f"[c{i}]" for i in range(len(pngs))) + f"hstack=inputs={len(pngs)}[o]"
        else:  # a retained cover alone (hstack needs two inputs)
            filt += "[c0]null[o]"
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", filt, "-map", "[o]", "-frames:v", "1",
                        str(renders / f"CHOIX-{reel}.jpg")], check=True)
    logger.info("exports et planches CHOIX dans %s", renders)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", type=Path)
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    spec = json.loads((args.project / "covers.json").read_text(encoding="utf-8"))
    ids = build(args.project, spec)
    if args.export:
        export(args.project, spec, ids)


if __name__ == "__main__":
    main()
