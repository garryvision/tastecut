#!/usr/bin/env python3
"""Pairs of trial Reels that differ only by their opening (chantier E1 and E3, 13 December 2026).

Method (vault « Tests A-B avec peu de vues - recherche »): one Reel is one observation; the 3-second skip rate is
compared on a pair, views only beyond a ×2.7 gap. So a test is two versions of the same montage, identical after the
opening, both published as trial Reels (shown to non-followers), judged on `saut_3s_pct` at 7 days. Only the
opening changes: the documentary side of the montage stays whole. Registry: review/registre-tests.csv
(tools/ab_registry.py computes the verdicts). Nothing is published without the creator's « publie » on each exact version.

    python3 -I tools/ab_paire.py preparer edits/<projet> <plan-B.json> --ouverture-a geste-en-cours --ouverture-b phrase-forte
    python3 -I tools/ab_paire.py publie <id_test> A <lien instagram>      # after the creator's « publie » and the upload
    python3 -I tools/ab_paire.py relever                                  # views and skip rate from the IG readings
    python3 -I tools/ab_paire.py bilan                                    # verdict on openings (pairs and all Reels)

`preparer` refuses a B that changes anything after the first OPENING_S seconds; it builds B in edits/<projet>-ouv-b
(APFS clone of the folder, B's plan, build_edit.py) and writes two registry rows. Opening codes: `etages.py codes`.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from ab_registry import COLUMNS, REGISTRY  # noqa: E402
from build_edit import place_shots  # noqa: E402

OPENING_S = 3.0
STATS = ROOT / "review/reels-api-stats.csv"
READINGS = {"vues_24h": 1, "vues_72h": 3, "vues_7j": 7}
SKIP_DAY = 7
SHOT_KEYS = ("src", "in", "dur", "rate", "audio")

logger = logging.getLogger("ab_paire")


def after_opening(plan: dict) -> list[tuple]:
    """The shots that start after the opening window, as comparable tuples."""
    return [tuple(s.get(k) for k in SHOT_KEYS) for s in place_shots(plan["shots"]) if s["start"] >= OPENING_S]


def same_after_opening(plan_a: dict, plan_b: dict) -> bool:
    tail_a, tail_b = after_opening(plan_a), after_opening(plan_b)
    return bool(tail_a) and tail_a[-len(tail_b):] == tail_b if len(tail_b) <= len(tail_a) else tail_b[-len(tail_a):] == tail_a


def read_registry() -> list[dict]:
    with REGISTRY.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_registry(rows: list[dict]) -> None:
    with REGISTRY.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows({k: r.get(k, "") for k in COLUMNS} for r in rows)


def prepare(project: Path, plan_b_path: Path, code_a: str, code_b: str) -> str:
    plan_a = json.loads((project / "plan.json").read_text(encoding="utf-8"))
    plan_b = json.loads(plan_b_path.read_text(encoding="utf-8"))
    if not same_after_opening(plan_a, plan_b):
        raise SystemExit(f"B change autre chose que les {OPENING_S:g} premières secondes : un test = une seule différence")
    folder_b = project.with_name(project.name + "-ouv-b")
    if not folder_b.exists():
        subprocess.run(["cp", "-cR", str(project), str(folder_b)], check=True)  # APFS clone: no extra disk space
    (folder_b / "plan.json").write_text(json.dumps(plan_b, ensure_ascii=False, indent=2), encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(TOOLS / "build_edit.py"), str(folder_b / "plan.json")], check=True)
    test_id = f"ouverture-{project.name[11:]}-{datetime.now():%Y%m%d}"
    rows = [r for r in read_registry() if r["id_test"] != test_id]
    for variant, folder, code in (("A", project, code_a), ("B", folder_b, code_b)):
        rows.append({"id_test": test_id, "variable": "ouverture", "variante": variant, "plan": str(folder.relative_to(ROOT)),
                     "reel": folder.name, "essai": "oui", "note": f"ouverture {code}"})
    write_registry(rows)
    logger.info(f"{test_id} : A = {project.name} ({code_a}), B = {folder_b.name} ({code_b}) ; rendre B par "
                "finish_export.sh, montrer les deux au créateur ; rien ne part sans son « publie »")
    return test_id


def mark_published(test_id: str, variant: str, link: str) -> None:
    rows = read_registry()
    hit = [r for r in rows if r["id_test"] == test_id and r["variante"] == variant.upper()]
    if not hit:
        raise SystemExit(f"{test_id} {variant} absent du registre")
    now = datetime.now()
    hit[0].update(lien=link, date=f"{now:%Y-%m-%d}", heure=f"{now:%H:%M}")
    write_registry(rows)
    logger.info(f"{test_id} {variant} : publié, {link}")


def readings_by_link() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    with STATS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            out.setdefault(row["lien"].rstrip("/"), []).append(row)
    return out


def reading_at(readings: list[dict], published: datetime, days: int) -> dict | None:
    """The first reading made at least `days` days after publication."""
    due = published + timedelta(days=days)
    later = sorted((r for r in readings if datetime.fromisoformat(r["releve"]) >= due), key=lambda r: r["releve"])
    return later[0] if later else None


def collect() -> int:
    rows, readings, filled = read_registry(), readings_by_link(), 0
    for row in rows:
        if not row.get("lien") or not row.get("date"):
            continue
        published = datetime.fromisoformat(f"{row['date']}T{row.get('heure') or '00:00'}")
        mine = readings.get(row["lien"].rstrip("/"), [])
        for column, days in READINGS.items():
            got = reading_at(mine, published, days)
            if got and not row.get(column):
                row[column], filled = got["vues"], filled + 1
        got = reading_at(mine, published, SKIP_DAY)
        if got and not row.get("saut_3s_pct"):
            row["saut_3s_pct"], filled = got["saut_pct"], filled + 1
    write_registry(rows)
    logger.info(f"{filled} valeur(s) ajoutée(s) au registre")
    return filled


def report() -> None:
    pairs = {r["id_test"] for r in read_registry() if r["variable"] == "ouverture"}
    logger.info(f"Paires d'ouvertures inscrites : {len(pairs)} (premier verdict de piste à 3, de règle à 5 sur le saut à 3 s)")
    subprocess.run([sys.executable, "-I", str(TOOLS / "ab_registry.py"), "verdict", "ouverture", "--metric", "saut"], check=False)
    logger.info("Sur tous les Reels publiés, par type d'ouverture (non apparié, à lire avec prudence) :")
    subprocess.run([sys.executable, "-I", str(TOOLS / "etages.py"), "groupes", "--par", "ouverture"], check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("preparer")
    prep.add_argument("projet", type=Path)
    prep.add_argument("plan_b", type=Path)
    prep.add_argument("--ouverture-a", required=True)
    prep.add_argument("--ouverture-b", required=True)
    pub = sub.add_parser("publie")
    pub.add_argument("id_test")
    pub.add_argument("variante", choices=["A", "B", "a", "b"])
    pub.add_argument("lien")
    sub.add_parser("relever")
    sub.add_parser("bilan")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "preparer":
        prepare(args.projet.resolve(), args.plan_b, args.ouverture_a, args.ouverture_b)
    elif args.command == "publie":
        mark_published(args.id_test, args.variante, args.lien)
    elif args.command == "relever":
        collect()
    else:
        report()
    return 0


if __name__ == "__main__":
    sys.exit(main())
