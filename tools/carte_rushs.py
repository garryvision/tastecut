"""Carte des rushs du disque : ce que contient chaque journée de 01_RAW, ce qui en a déjà été tiré.

Pour chaque dossier de journée (01_RAW/2026/<mois>/<jour>, 01_RAW/2025/<dossier>) : nombre de rushs, durée totale,
taille, état du dérushage (`derush/<jour>`), montages faits (`edits/<jour>-*`), et une planche d'une image par rush
(prise à 40 % du rush) dans `review/carte-rushs/<jour>.jpg`, pour choisir des idées sur les images (règle 22).

    python3 -I tools/carte_rushs.py inventaire          # rapide : durées, états, review/carte-rushs/carte.md
    python3 -I tools/carte_rushs.py planches [--jour 07_05] [--refaire]   # lourd (lecture du disque) : file d'attente
    python3 -I tools/carte_rushs.py jour 2026-07-06     # ce qui a déjà été tiré d'une journée (avant toute orchestration)

Une journée « déjà tirée » : montages et briefs du système (dossier daté ou extraits venus de ce jour) et Reels
« ARCHIVE <date> » publiés par le créateur (`journee_usages.py`, 14 décembre 2026).

Les planches existantes ne sont pas refaites sans --refaire. Ordre des images : celui des noms de fichiers.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from journee_usages import archives_by_day, montages_by_day, report

ROOT = Path(__file__).resolve().parent.parent
RAW_ROOT = Path.home() / "Movies" / "Rushes"
OUT = ROOT / "review" / "carte-rushs"
VIDEO_EXT = {".mp4", ".mov"}
FRAME_AT = 0.4
THUMB_W, THUMB_H, COLUMNS = 320, 180, 8
DAY_RE = re.compile(r"^(\d{2})_(\d{2})")

logger = logging.getLogger("carte_rushs")


def day_folders() -> list[tuple[str, Path]]:
    """(key, folder): key is YYYY-MM-DD for dated folders, else YYYY-<folder name>."""
    days = []
    for year in sorted(p for p in RAW_ROOT.iterdir() if p.is_dir()):
        months = [m for m in sorted(year.iterdir()) if m.is_dir()]
        for month in months:
            subs = [d for d in sorted(month.iterdir()) if d.is_dir() and DAY_RE.match(d.name)]
            if not subs:
                days.append((f"{year.name}-{month.name}", month))
            for d in subs:
                mm, dd = DAY_RE.match(d.name).groups()
                days.append((f"{year.name}-{mm}-{dd}", d))
    return days


def rushes(folder: Path) -> list[Path]:
    found = [p for p in folder.rglob("*") if p.suffix.lower() in VIDEO_EXT and not p.name.startswith("._")]
    return sorted(p for p in found if len(p.relative_to(folder).parts) <= 3)


def duration_s(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=False).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def state(key: str, folder: Path, montages: dict, archives: dict) -> dict:
    files = rushes(folder)
    edits = [f"{m['montage']} ({m['statut']})" for m in montages.get(key, [])]
    return {"jour": key, "dossier": str(folder.relative_to(RAW_ROOT)), "rushs": len(files),
            "minutes": round(sum(duration_s(f) for f in files) / 60, 1),
            "go": round(sum(f.stat().st_size for f in files) / 1e9, 1),
            "derush": (ROOT / "derush" / key).is_dir(), "montages": edits, "archives": archives.get(key, []),
            "planche": (OUT / f"{key}.jpg").exists()}


def write_map(rows: list[dict]) -> Path:
    lines = ["# Carte des rushs du disque", "", "Généré par `tools/carte_rushs.py inventaire` : ne pas modifier à la main.", "",
             "| Jour | Dossier | Rushs | Minutes | Go | Dérushé | Montages du système | Archives du créateur | Planche |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['jour']} | {r['dossier']} | {r['rushs']} | {r['minutes']} | {r['go']} | "
                     f"{'oui' if r['derush'] else ''} | {len(r['montages']) or ''} | {len(r['archives']) or ''} | "
                     f"{'oui' if r['planche'] else ''} |")
    total = sum(r["minutes"] for r in rows)
    untouched = [r for r in rows if not r["derush"] and not r["montages"] and not r["archives"]]
    lines += ["", f"{len(rows)} journées, {total / 60:.0f} h de rushs ; {len(untouched)} journées jamais dérushées, montées ni publiées "
              f"({sum(r['minutes'] for r in untouched) / 60:.0f} h)."]
    path = OUT / "carte.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "carte.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def sheet(key: str, folder: Path, redo: bool) -> Path | None:
    target = OUT / f"{key}.jpg"
    files = rushes(folder)
    if not files or (target.exists() and not redo):
        return None
    fit = f"scale={THUMB_W}:{THUMB_H}:force_original_aspect_ratio=decrease,pad={THUMB_W}:{THUMB_H}:(ow-iw)/2:(oh-ih)/2"
    with tempfile.TemporaryDirectory() as tmp:
        for i, f in enumerate(files, 1):
            at = duration_s(f) * FRAME_AT
            subprocess.run(["nice", "-n", "15", "ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(f),
                            "-frames:v", "1", "-vf", fit, f"{tmp}/{i:04d}.jpg"], check=False)
        rows = -(-len(files) // COLUMNS)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{tmp}/%04d.jpg", "-vf", f"tile={COLUMNS}x{rows}",
                        "-frames:v", "1", "-q:v", "4", str(target)], check=False)
    return target if target.exists() else None


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["inventaire", "planches", "jour"])
    parser.add_argument("--jour", help="filtre sur le nom du dossier ou la clé, ex. 07_05 ou 2026-07-05")
    parser.add_argument("--refaire", action="store_true")
    args = parser.parse_args()
    if args.action == "jour":
        if not args.jour:
            parser.error("jour demande --jour AAAA-MM-JJ")
        print(report(args.jour))
        return 0
    if not RAW_ROOT.is_dir():
        logger.error(f"disque des rushs absent : {RAW_ROOT}")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    days = [(k, f) for k, f in day_folders() if not args.jour or args.jour in k or args.jour in f.name]
    if args.action == "planches":
        for key, folder in days:
            done = sheet(key, folder, args.refaire)
            if done:
                logger.info(f"{key} : {done.relative_to(ROOT)}")
    montages, archives = montages_by_day(), archives_by_day()
    rows = [state(k, f, montages, archives) for k, f in days]
    logger.info(f"carte : {write_map(rows).relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
