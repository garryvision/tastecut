#!/usr/bin/env python3
"""Résume les courbes motion/NNNN.csv (motion_curve.py) en segments calme / actif / caméra.

Seuils par rush (centiles) avec planchers absolus :
- actif : énergie > max(ACTIVE_FLOOR, ACTIVE_FACTOR × p10 du rush). Le p10 estime
  le bruit de fond d'un plan fixe sans geste ; le facteur exige un changement
  nettement au-dessus de ce fond.
- caméra probable : part de pixels changés > max(CAMERA_FLOOR_PCT, p90 du rush)
  ET énergie > seuil actif. Un geste de main dans un plan large touche une petite
  part de l'image ; un déplacement de caméra en touche presque toute la surface.
Les segments de moins de MIN_SEGMENT_S sont fusionnés avec le précédent.

Exemple :
    python3 -I tools/motion_summary.py review/bloc/motion --rushes 0034 0035 > review/bloc/motion/RESUME.md
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from pathlib import Path

ACTIVE_FLOOR = 1.0        # niveaux de luminance moyens, au-dessus du bruit HEVC (~0,1 à 0,3)
ACTIVE_FACTOR = 3.0
CAMERA_FLOOR_PCT = 35.0   # % de pixels changés en moyenne sur la seconde
MIN_SEGMENT_S = 2
LABELS = {"calme": "calme", "actif": "actif", "camera": "mouvement de caméra probable"}

logger = logging.getLogger("motion_summary")


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def load(path: Path) -> list[tuple[int, float, float]]:
    with path.open(encoding="utf-8") as handle:
        return [(int(r["seconde"]), float(r["energie"]), float(r["etalement"])) for r in csv.DictReader(handle)]


def classify(rows: list[tuple[int, float, float]]) -> tuple[list[str], float, float]:
    energies = [r[1] for r in rows]
    spreads = [r[2] for r in rows]
    active = max(ACTIVE_FLOOR, ACTIVE_FACTOR * percentile(energies, 0.10))
    camera = max(CAMERA_FLOOR_PCT, percentile(spreads, 0.90))
    labels = []
    for _, energy, spread in rows:
        if energy > active and spread > camera:
            labels.append("camera")
        elif energy > active:
            labels.append("actif")
        else:
            labels.append("calme")
    return labels, active, camera


def segments(labels: list[str]) -> list[list]:
    runs: list[list] = []
    for second, label in enumerate(labels):
        if runs and runs[-1][2] == label:
            runs[-1][1] = second + 1
        else:
            runs.append([second, second + 1, label])
    merged: list[list] = []
    for run in runs:
        short = run[1] - run[0] < MIN_SEGMENT_S
        if merged and (short or merged[-1][2] == run[2]):
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    if len(merged) > 1 and merged[0][1] - merged[0][0] < MIN_SEGMENT_S:
        first = merged.pop(0)
        merged[0][0] = first[0]
    return merged


def fr(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def describe(rows: list[tuple[int, float, float]], start: int, end: int, label: str) -> str:
    """Ligne de segment ; pour actif et caméra, énergie moyenne et seconde du pic."""
    line = f"- {start}–{end} s : {LABELS[label]}"
    if label == "calme":
        return line
    window = rows[start:end]
    peak = max(window, key=lambda r: r[1])
    mean = sum(r[1] for r in window) / len(window)
    return f"{line} (énergie moy. {fr(mean)}, pic {fr(peak[1])} à {peak[0]} s, {peak[2]:.0f} % de pixels)"


def appraisal(rows: list[tuple[int, float, float]], labels: list[str]) -> str:
    total = len(labels)
    share = {key: round(100 * labels.count(key) / total) for key in LABELS}
    peak = max(rows, key=lambda r: r[1])
    return (f"avant fusion, {share['actif']} % des secondes actives, {share['calme']} % calmes, "
            f"{share['camera']} % caméra probable ; pic d'énergie {fr(peak[1])} à {peak[0]} s "
            f"({peak[2]:.0f} % de pixels changés).")


def render(name: str, rows: list[tuple[int, float, float]]) -> list[str]:
    labels, active, camera = classify(rows)
    lines = [f"## {name} ({len(rows)} s)", "",
             f"Seuils : actif si énergie > {fr(active, 2)} ; caméra si en plus pixels changés > {camera:.0f} %.", ""]
    for start, end, label in segments(labels):
        lines.append(describe(rows, start, end, label))
    lines += ["", f"Mesure : {appraisal(rows, labels)}", ""]
    return lines


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("motion_dir", type=Path)
    parser.add_argument("--rushes", nargs="+", required=True)
    args = parser.parse_args()
    out: list[str] = []
    for name in args.rushes:
        path = args.motion_dir / f"{name}.csv"
        if not path.is_file():
            logger.error(f"{path} absent")
            continue
        out += render(name, load(path))
    sys.stdout.write("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
