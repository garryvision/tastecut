#!/usr/bin/env python3
"""Repère les b-rolls d'une journée : plans tournés pour l'habillage, sans parole.

Deux habitudes de tournage du créateur (retour du 30 octobre 2026) :
- rush court sans parole : fenêtre, gros plan sur l'aérographe, flacon d'encre ;
- plan fixe en fin de rush long : après la dernière phrase, la caméra reste posée.

Sources : courbes motion/NNNN.csv (motion_curve.py) et journaux whisper NNNN.log
(segments « [hh:mm:ss.mmm --> hh:mm:ss.mmm] texte »). Avec --raw, une image au
milieu de chaque candidat est extraite dans une planche, pour nommer le sujet en
un seul regard.

Exemple :
    python3 -I tools/broll_detect.py review/bloc-2026-04-27/motion \\
        review/intake-2026-04-27/transcripts --raw "~/Movies/Rushes/2026/04/04_27" \\
        --planche review/bloc-2026-04-27/broll.jpg > review/bloc-2026-04-27/BROLL.md
"""

from __future__ import annotations

import argparse
import logging
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from motion_summary import classify, load

SHORT_RUSH_S = 30          # au-delà, un rush sans parole est un plan de travail, pas un b-roll
MAX_SPEECH_SHARE = 0.2     # part de parole tolérée dans un rush court (un mot lâché)
MIN_TAIL_S = 4             # plan fixe de fin : assez long pour un plan de 1,3 à 3 s
TAIL_MARGIN_S = 1          # la dernière seconde est souvent la main qui coupe la caméra
MAX_CAMERA_SHARE = 0.2     # un plan fixe ne bouge presque pas
THUMB_WIDTH = 480
TILE_COLUMNS = 4

SEGMENT = re.compile(r"^\[(\d+):(\d+):([\d.]+) --> (\d+):(\d+):([\d.]+)\]\s+(.*\S)")
logger = logging.getLogger("broll_detect")


def speech(log: Path) -> list[tuple[float, float]]:
    """Intervalles parlés d'un journal whisper ; vide si le journal manque."""
    if not log.exists():
        return []
    spans = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        match = SEGMENT.match(line)
        if match:
            h1, m1, s1, h2, m2, s2, _ = match.groups()
            spans.append((int(h1) * 3600 + int(m1) * 60 + float(s1), int(h2) * 3600 + int(m2) * 60 + float(s2)))
    return spans


def camera_share(labels: list[str], start: int, end: int) -> float:
    window = labels[start:end]
    return sum(label == "camera" for label in window) / len(window) if window else 0.0


def candidates(rush: str, motion_dir: Path, transcripts: Path) -> list[dict]:
    rows = load(motion_dir / f"{rush}.csv")
    if not rows:
        return []
    duration = len(rows)
    labels, _, _ = classify(rows)
    spans = speech(transcripts / f"{rush}.log")
    spoken = sum(end - start for start, end in spans)
    found = []
    if duration <= SHORT_RUSH_S and spoken <= MAX_SPEECH_SHARE * duration:
        found.append({"rush": rush, "debut": 0, "fin": duration, "type": "rush court sans parole"})
    elif not spans:
        found.append({"rush": rush, "debut": 0, "fin": duration, "type": "rush long sans parole (geste ou b-roll)"})
    else:
        start = int(max(end for _, end in spans)) + 1
        end = duration - TAIL_MARGIN_S
        if end - start >= MIN_TAIL_S and camera_share(labels, start, end) <= MAX_CAMERA_SHARE:
            found.append({"rush": rush, "debut": start, "fin": end, "type": "plan fixe de fin"})
    for item in found:
        item["camera"] = camera_share(labels, item["debut"], item["fin"])
    return found


def planche(items: list[dict], raw: Path, output: Path) -> None:
    """Une image au milieu de chaque candidat, numérotée dans l'ordre du tableau."""
    with tempfile.TemporaryDirectory() as tmp:
        for index, item in enumerate(items, 1):
            sources = sorted(raw.glob(f"*_{item['rush']}_D.MP4"))
            if not sources:
                logger.error("rush introuvable dans %s : %s", raw, item["rush"])
                continue
            middle = (item["debut"] + item["fin"]) / 2
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", f"{middle:.1f}", "-i", str(sources[0]),
                 "-frames:v", "1", "-vf", f"scale={THUMB_WIDTH}:-2", f"{tmp}/{index:03d}.jpg"],
                check=True,
            )
        rows = -(-len(items) // TILE_COLUMNS)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-pattern_type", "glob", "-i", f"{tmp}/*.jpg",
             "-vf", f"tile={TILE_COLUMNS}x{rows}", "-frames:v", "1", str(output)],
            check=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("motion_dir", type=Path)
    parser.add_argument("transcripts", type=Path)
    parser.add_argument("--rushes", nargs="*", help="par défaut, tous les CSV du dossier")
    parser.add_argument("--raw", type=Path, help="dossier des rushs, pour la planche")
    parser.add_argument("--planche", type=Path, help="image de sortie (avec --raw)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    rushes = args.rushes or sorted(p.stem for p in args.motion_dir.glob("[0-9]*.csv"))
    items = [item for rush in rushes for item in candidates(rush, args.motion_dir, args.transcripts)]
    print("| # | Rush | Entrée | Sortie | Type | Caméra en mouvement | Sujet |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for index, item in enumerate(items, 1):
        print(f"| {index} | {item['rush']} | {item['debut']} s | {item['fin']} s | {item['type']} "
              f"| {item['camera']:.0%} | |")
    if args.raw and args.planche and items:
        try:
            planche(items, args.raw, args.planche)
        except subprocess.CalledProcessError:
            logger.exception("planche non produite")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
