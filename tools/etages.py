#!/usr/bin/env python3
"""Judge each published Reel on the indicator of its funnel stage, and compare openings, formats or music on real views.

Vault: « Funnel des Reels - découverte, relation, conversion » (one stage per Reel, judged on its own indicator) and
« Dépôts GitHub pour le système de montage - recherche du 12 décembre », improvements 1 and 2.

Sources, read only: review/reels-publications.csv (one row per publication: etage, ouverture, premiere_image, montage)
and review/reels-api-stats.csv (readings of tools/ig_stats.py; the latest reading of each Reel is used).
Only Reels older than MIN_AGE_H at their latest reading are judged.

    python3 -I tools/etages.py codes                      # opening and first-frame codes, indicator of each stage
    python3 -I tools/etages.py table                      # every judged Reel against the median of its stage
    python3 -I tools/etages.py groupes --par ouverture    # or premiere_image, etage, format, musique, montage
    python3 -I tools/etages.py a-coder                    # publications whose opening is not coded yet
    python3 -I tools/etages.py json                       # review/etages.json, for a dashboard

NAWP (normalised average watch percentage, SnapUGC dataset): average watch time ÷ length, so that an 11 s and a 46 s
Reel compare. A group is an « observation » under MIN_GROUP distinct montages; above, a « motif à confirmer » when its median skip
rate differs from the account median by more than NOISE_SKIP_PTS. Never a rule: rules come from the creator or two cases.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import statistics
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder

ROOT = Path(__file__).resolve().parent.parent
PUBLICATIONS = ROOT / "review" / "reels-publications.csv"
API_STATS = ROOT / "review" / "reels-api-stats.csv"
MIN_AGE_H = 48            # a Reel younger than this is still in its first waves (claude-retention-teardown rule)
MIN_GROUP = 3             # fewer Reels in a group: an observation, not a pattern
NOISE_SKIP_PTS = 5.0      # skip-rate gap (points) under which two groups are not told apart; to calibrate
RATE_BASE = 1_000
SECONDS_PER_HOUR = 3_600
NEW_COLUMNS = ["ouverture", "premiere_image", "montage"]

OPENINGS = {  # typology of the research « Hooks des vidéos courtes » (docs/explanation/publishing-research.md)
    "geste-en-cours": "la première image montre déjà une action qui change quelque chose",
    "resultat-d-abord": "l'œuvre finie 0,5 à 1 s, puis retour au début",
    "transformation-promise": "matière brute si loin du résultat qu'on reste pour le passage",
    "phrase-forte": "une phrase parlée forte dès les premières secondes",
    "question": "une question ou une boucle ouverte, dite ou écrite",
    "enjeu": "une difficulté ou un risque concret",
    "image-inhabituelle": "une image que personne d'autre ne peut montrer",
    "attaque-sonore": "un son net à la première image",
    "boucle": "la fin raccorde au début",
    "episode": "un épisode d'une série sur une œuvre",
    "visage-parle": "visage face caméra qui parle d'emblée",
    "texte-accroche": "un texte d'accroche à l'écran",
    "contemplation": "pas de hook : une image qui se regarde",
}
FIRST_FRAMES = {
    "gros-plan-matiere": "matière ou détail en gros plan",
    "mains-geste": "mains en train de faire",
    "oeuvre-entiere": "l'œuvre entière lisible",
    "visage": "visage du créateur",
    "plan-moyen-atelier": "le créateur ou l'œuvre dans l'atelier, plan moyen",
    "plan-large-lieu": "lieu en plan large",
    "ecran": "un écran filmé",
    "texte": "un texte domine l'image",
}
STAGES = {  # indicator that judges each stage, then what to read next to it
    "decouverte": ("vues", "taux de saut (bas = mieux), NAWP, abonnés gagnés (registre-tests.csv)"),
    "relation": ("actions_1000", "NAWP, commentaires pour 1 000 vues"),
    "conversion": ("messages", "visites du profil et demandes : non relevées par l'API, à saisir dans registre-tests.csv"),
}

logger = logging.getLogger("etages")


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def number(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def latest_readings() -> dict[str, dict[str, str]]:
    """Latest API reading of each Reel, keyed by its link."""
    latest: dict[str, dict[str, str]] = {}
    for row in read_rows(API_STATS):
        if row["lien"] and (row["lien"] not in latest or row["releve"] >= latest[row["lien"]]["releve"]):
            latest[row["lien"]] = row
    return latest


def age_hours(reading: dict[str, str]) -> float | None:
    published = reading.get("publie_a") or reading.get("publie_le")
    if not published:
        return None
    delta = datetime.fromisoformat(reading["releve"][:16]) - datetime.fromisoformat(published[:16].rstrip("Z"))
    return delta.total_seconds() / SECONDS_PER_HOUR


def metrics(publication: dict[str, str], reading: dict[str, str]) -> dict:
    """Per-Reel numbers used by every view: views, skip rate, NAWP, saves and shares per 1 000 views."""
    views = number(reading["vues"]) or 0
    length = number(publication.get("duree_s"))
    watch = number(reading.get("temps_moyen_ms"))
    actions = sum(number(reading.get(k)) or 0 for k in ("enregistrements", "partages"))
    return {**publication, "vues": views, "saut": number(reading.get("saut_pct")),
            "nawp": round(watch / 1000 / length, 2) if watch and length else None,
            "actions_1000": round(actions / views * RATE_BASE, 1) if views else None,
            "commentaires_1000": round((number(reading.get("commentaires")) or 0) / views * RATE_BASE, 1) if views else None,
            "age_h": age_hours(reading), "messages": None}


def judged_reels() -> list[dict]:
    """Every publication with an API reading older than MIN_AGE_H."""
    latest = latest_readings()
    reels = []
    for publication in read_rows(PUBLICATIONS):
        reading = latest.get(publication.get("lien", ""))
        if reading:
            row = metrics(publication, reading)
            if row["age_h"] is not None and row["age_h"] >= MIN_AGE_H:
                reels.append(row)
    return reels


def median(values: list[float | None]) -> float | None:
    kept = [v for v in values if v is not None]
    return round(statistics.median(kept), 2) if kept else None


def mean(values: list[float | None]) -> float | None:
    """Fallback when a median is 0 because most Reels have no save nor share yet."""
    kept = [v for v in values if v is not None]
    return round(statistics.fmean(kept), 2) if kept else None


def fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:g}"


def show_table(reels: list[dict]) -> None:
    """Each Reel against the median of its stage, on that stage's indicator."""
    logger.info("| Reel | Étage | Ouverture | Vues | Saut % | NAWP | Actions/1000 | Indicateur ÷ médiane de l'étage |")
    logger.info("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in sorted(reels, key=lambda r: (r.get("etage", ""), -r["vues"])):
        stage = row.get("etage") or ""
        key = STAGES.get(stage, ("vues", ""))[0]
        peers = median([r[key] for r in reels if r.get("etage") == stage]) or mean([r[key] for r in reels if r.get("etage") == stage])
        ratio = f"×{row[key] / peers:.2f} ({key})" if row[key] is not None and peers else f"— ({key})"
        logger.info(f"| {row['id']} | {stage or '?'} | {row.get('ouverture') or '?'} | {row['vues']:g} | {fmt(row['saut'])} | "
                    f"{fmt(row['nawp'])} | {fmt(row['actions_1000'])} | {ratio} |")
    logger.info(f"\n{len(reels)} Reels de plus de {MIN_AGE_H} h. Étage vide : à renseigner dans {PUBLICATIONS.name}.")


def montages(group: list[dict]) -> int:
    """Distinct montages: two formats or two musics of one montage are not two independent cases."""
    return len({r.get("montage") or r["id"] for r in group})


def label(group: list[dict], account_skip: float | None) -> str:
    if montages(group) < MIN_GROUP:
        return "observation"
    skip = median([r["saut"] for r in group])
    if skip is None or account_skip is None or abs(skip - account_skip) <= NOISE_SKIP_PTS:
        return "pas d'écart au-dessus du bruit"
    return "motif à confirmer"


def show_groups(reels: list[dict], column: str) -> None:
    """Medians per value of a column of the publications (ouverture, premiere_image, etage, format, musique…)."""
    account_skip = median([r["saut"] for r in reels])
    account_views = median([r["vues"] for r in reels])
    groups: dict[str, list[dict]] = {}
    for row in reels:
        groups.setdefault(row.get(column) or "(non codé)", []).append(row)
    logger.info(f"| {column} | Reels (montages) | Vues médianes | ÷ compte | Saut médian % | NAWP médian | Actions/1000 | Lecture |")
    logger.info("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for value, group in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        views = median([r["vues"] for r in group])
        share = f"×{views / account_views:.2f}" if views and account_views else "—"
        logger.info(f"| {value} | {len(group)} ({montages(group)}) | {fmt(views)} | {share} | {fmt(median([r['saut'] for r in group]))} | "
                    f"{fmt(median([r['nawp'] for r in group]))} | {fmt(median([r['actions_1000'] for r in group]))} | "
                    f"{label(group, account_skip)} |")
    logger.info(f"\nCompte : {len(reels)} Reels, vues médianes {fmt(account_views)}, saut médian {fmt(account_skip)} %. "
                f"Une ligne « motif à confirmer » reste une hypothèse jusqu'à décision du créateur.")


def show_codes() -> None:
    logger.info("Ouverture (colonne `ouverture`) :")
    for code, meaning in OPENINGS.items():
        logger.info(f"  {code:24} {meaning}")
    logger.info("Première image (colonne `premiere_image`) :")
    for code, meaning in FIRST_FRAMES.items():
        logger.info(f"  {code:24} {meaning}")
    logger.info("Étage (colonne `etage`) et indicateur qui le juge :")
    for stage, (key, then) in STAGES.items():
        logger.info(f"  {stage:24} {key} ; puis {then}")


def ensure_columns() -> None:
    """Add the coding columns to the publications file once, keeping every row."""
    rows = read_rows(PUBLICATIONS)
    if not rows or all(c in rows[0] for c in NEW_COLUMNS):
        return
    fields = list(rows[0]) + [c for c in NEW_COLUMNS if c not in rows[0]]
    with PUBLICATIONS.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({**{c: "" for c in NEW_COLUMNS}, **row} for row in rows)
    logger.info(f"Colonnes ajoutées à {PUBLICATIONS.name} : {', '.join(NEW_COLUMNS)}")


def show_to_code() -> None:
    for row in read_rows(PUBLICATIONS):
        missing = [c for c in ("etage", "ouverture", "premiere_image", "montage") if not row.get(c)]
        unknown = [v for v, codes in ((row.get("ouverture"), OPENINGS), (row.get("premiere_image"), FIRST_FRAMES)) if v and v not in codes]
        if missing or unknown:
            logger.info(f"{row['id']:28} manque : {', '.join(missing) or '—'}" + (f" ; codes inconnus : {', '.join(unknown)}" if unknown else ""))


def group_rows(reels: list[dict], column: str) -> list[dict]:
    """Medians per value of a column, for the JSON output."""
    account_skip = median([r["saut"] for r in reels])
    groups: dict[str, list[dict]] = {}
    for row in reels:
        groups.setdefault(row.get(column) or "(non codé)", []).append(row)
    return [{"valeur": value, "reels": len(group), "montages": montages(group), "vues": median([r["vues"] for r in group]),
             "saut": median([r["saut"] for r in group]), "nawp": median([r["nawp"] for r in group]),
             "actions_1000": median([r["actions_1000"] for r in group]), "lecture": label(group, account_skip)}
            for value, group in sorted(groups.items(), key=lambda kv: -len(kv[1]))]


def write_json() -> Path:
    """review/etages.json: every judged Reel and its groups, recomputed after each reading (tools/ig_stats.py)."""
    from presets import montage_preset
    reels = judged_reels()
    for row in reels:
        row["preset"] = montage_preset(row.get("montage", "")) or ""
    keep = ("id", "reel", "etage", "ouverture", "premiere_image", "montage", "preset", "format", "musique", "vues",
            "saut", "nawp", "actions_1000", "commentaires_1000", "age_h")
    data = {"genere_le": datetime.now().isoformat(timespec="minutes"), "age_min_h": MIN_AGE_H,
            "compte": {"reels": len(reels), "vues": median([r["vues"] for r in reels]), "saut": median([r["saut"] for r in reels])},
            "reels": [{k: row.get(k) for k in keep} for row in reels],
            "groupes": {c: group_rows(reels, c) for c in ("etage", "ouverture", "premiere_image", "preset", "format")}}
    out = ROOT / "review" / "etages.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("codes")
    commands.add_parser("table")
    groups = commands.add_parser("groupes")
    groups.add_argument("--par", default="ouverture")
    commands.add_parser("a-coder")
    commands.add_parser("json", help="écrire review/etages.json")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ensure_columns()
    if args.command == "codes":
        show_codes()
    elif args.command == "table":
        show_table(judged_reels())
    elif args.command == "groupes":
        show_groups(judged_reels(), args.par)
    elif args.command == "json":
        logger.info(f"écrit : {write_json()}")
    else:
        show_to_code()


if __name__ == "__main__":
    main()
