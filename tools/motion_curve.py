#!/usr/bin/env python3
"""Courbe de mouvement par seconde d'un rush vidéo, sans regarder d'image.

Décode en basse résolution (ffmpeg, VideoToolbox si possible), calcule la
différence absolue entre images successives et agrège par seconde :
- energie : moyenne de la différence (YAVG), quantité de changement ;
- etalement : part des pixels (%) dont la luminance change de plus de
  CHANGE_LEVEL niveaux ; haute quand presque toute l'image bouge, signe d'un
  mouvement de caméra plutôt que d'un geste local ;
- pic : maximum de YAVG dans la seconde.

Lecture seule sur la source. Exemple :
    python3 -I tools/motion_curve.py --out review/x/motion ~/Movies/Rushes/DJI_*_0039_D.MP4
"""

from __future__ import annotations

import argparse
import csv
import logging
import re
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

SAMPLE_FPS = 4
SAMPLE_WIDTH = 160
CHANGE_LEVEL = 8  # au-dessus du bruit de compression HEVC (1 à 3 niveaux)
RUSH_NUMBER = re.compile(r"_(\d{4})_D$")
FRAME_LINE = re.compile(r"pts_time:([0-9.]+)")
STAT_LINE = re.compile(r"lavfi\.signalstats\.YAVG=([0-9.]+)")

logger = logging.getLogger("motion_curve")


def ffmpeg_command(source: Path, stats_dir: Path, hwaccel: bool) -> list[str]:
    """Construit la commande ffmpeg : énergie, puis part de pixels changés après seuillage."""
    filters = (
        f"fps={SAMPLE_FPS},scale={SAMPLE_WIDTH}:-2,format=gray,"
        "tblend=all_mode=difference,signalstats,"
        f"metadata=print:file={stats_dir / 'energy.txt'},"
        f"lut=y='if(gt(val,{CHANGE_LEVEL}),255,0)',signalstats,"
        f"metadata=print:file={stats_dir / 'spread.txt'}"
    )
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
    if hwaccel:
        command += ["-hwaccel", "videotoolbox"]
    return command + ["-i", str(source), "-map", "0:v:0", "-an", "-vf", filters, "-f", "null", "-"]


def extract_frames(source: Path) -> list[tuple[float, float, float]]:
    """Retourne (temps, énergie, part de pixels changés en %) par paire d'images échantillonnées."""
    with tempfile.TemporaryDirectory() as tmp:
        stats_dir = Path(tmp)
        for hwaccel in (True, False):
            result = subprocess.run(ffmpeg_command(source, stats_dir, hwaccel), text=True, capture_output=True)
            if result.returncode == 0:
                break
            logger.warning(f"{source.name} : échec ffmpeg (hwaccel={hwaccel}) : {result.stderr[-300:]}")
        else:
            raise RuntimeError(f"ffmpeg n'a pas pu décoder {source}")
        energy = parse_stats((stats_dir / "energy.txt").read_text(encoding="utf-8"))
        spread = parse_stats((stats_dir / "spread.txt").read_text(encoding="utf-8"))
    return [(time, value, round(spread.get(time, 0.0) / 255 * 100, 2)) for time, value in energy.items()]


def parse_stats(text: str) -> dict[float, float]:
    """Analyse la sortie de metadata=print : {temps: YAVG}."""
    values: dict[float, float] = {}
    time: float | None = None
    for line in text.splitlines():
        frame = FRAME_LINE.search(line)
        if frame:
            time = float(frame.group(1))
            continue
        stat = STAT_LINE.search(line)
        if stat and time is not None:
            values[time] = float(stat.group(1))
            time = None
    return values


def per_second(frames: list[tuple[float, float, float]]) -> list[tuple[int, float, float, float]]:
    """Agrège par seconde entière : (seconde, energie, etalement, pic)."""
    buckets: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for time, yavg, ylow in frames:
        buckets[int(time)].append((yavg, ylow))
    rows = []
    for second in sorted(buckets):
        values = buckets[second]
        energy = sum(v[0] for v in values) / len(values)
        spread = sum(v[1] for v in values) / len(values)
        rows.append((second, round(energy, 3), round(spread, 3), round(max(v[0] for v in values), 3)))
    return rows


def write_csv(rows: list[tuple[int, float, float, float]], target: Path) -> None:
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["seconde", "energie", "etalement", "pic"])
        writer.writerows(rows)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sources", type=Path, nargs="+", help="Rushs vidéo (lecture seule)")
    parser.add_argument("--out", type=Path, required=True, help="Dossier des CSV")
    parser.add_argument("--force", action="store_true", help="Recalcule même si le CSV existe")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for source in args.sources:
        match = RUSH_NUMBER.search(source.stem)
        name = match.group(1) if match else source.stem
        target = args.out / f"{name}.csv"
        if target.is_file() and not args.force:
            logger.info(f"{name} : déjà calculé, ignoré ({target})")
            continue
        try:
            rows = per_second(extract_frames(source))
        except Exception:
            logger.exception(f"{source.name} : analyse impossible")
            continue
        write_csv(rows, target)
        logger.info(f"{name} : {len(rows)} s écrites dans {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
