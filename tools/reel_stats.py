#!/usr/bin/env python3
"""Dated statistics of the published Reels, to compare them and look for reasons.

Keeps every reading (a Reel can be read at any age), unlike review/registre-tests.csv, which holds the fixed
24 h / 72 h / 7 d readings of the A/B tests. Reels only shown to non-followers and Reels shared with followers
are listed apart: their views do not come from the same audience.

    python3 -I tools/reel_stats.py add recit-16x9 2557 --at 2026-11-05T11:44 --etat partage
    python3 -I tools/reel_stats.py table
    python3 -I tools/reel_stats.py portee

Sources: review/reels-publications.csv (one row per publication) and review/reels-stats.csv (one row per reading).
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLICATIONS = ROOT / "review" / "reels-publications.csv"
READINGS = ROOT / "review" / "reels-stats.csv"
ACTION_FIELDS = ["partages", "enregistrements", "likes", "commentaires", "abonnes"]
READING_COLUMNS = ["id", "releve", "etat", "vues", "part_abonnes_pct", *ACTION_FIELDS, "note"]
RATE_BASE = 1_000            # engagement counted per 1 000 views
RATE_FIELDS = ["likes", "commentaires", "enregistrements"]
STATES = {"essai": "Reels d'essai (non-abonnés seulement)", "partage": "Partagés aux abonnés"}
SECONDS_PER_DAY = 86_400
DATE_ONLY_LENGTH = 10        # "2026-10-30": publication hour unknown

logger = logging.getLogger("reel_stats")


def read_rows(path: Path) -> list[dict[str, str]]:
    """Return the rows of a CSV file, or nothing if it does not exist yet."""
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def add_reading(args: argparse.Namespace) -> None:
    """Append one reading after checking it against the publications and the earlier readings."""
    known = {row["id"] for row in read_rows(PUBLICATIONS)}
    if args.id not in known:
        raise ValueError(f"Reel inconnu : {args.id}. Connus : {', '.join(sorted(known))}")
    if args.vues < 0:
        raise ValueError("Le nombre de vues ne peut pas être négatif.")
    if args.part_abonnes is not None and not 0 <= args.part_abonnes <= 100:
        raise ValueError("La part d'abonnés doit être comprise entre 0 et 100.")
    moment = datetime.fromisoformat(args.at).isoformat(timespec="minutes")
    readings = read_rows(READINGS)
    if any(row["id"] == args.id and row["releve"] == moment for row in readings):
        raise ValueError(f"Relevé déjà saisi : {args.id} à {moment}.")
    share = "" if args.part_abonnes is None else str(args.part_abonnes)
    row = {"id": args.id, "releve": moment, "etat": args.etat, "vues": str(args.vues),
           "part_abonnes_pct": share, "note": args.note}
    row.update({field: "" if getattr(args, field) is None else str(getattr(args, field)) for field in ACTION_FIELDS})
    is_new = not READINGS.exists()
    with READINGS.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=READING_COLUMNS)
        if is_new:
            writer.writeheader()
        writer.writerow(row)
    logger.info("Relevé ajouté : %s, %s vues le %s.", args.id, args.vues, moment)


def age_label(published: str, moment: datetime) -> str:
    """Age of the Reel at the reading, marked approximate when the publication hour is unknown."""
    days = (moment - datetime.fromisoformat(published)).total_seconds() / SECONDS_PER_DAY
    return f"~{round(days)} j" if len(published) == DATE_ONLY_LENGTH else f"{days:.1f} j"


def pace_label(previous: dict[str, str] | None, last: dict[str, str]) -> str:
    """Views gained per day since the previous reading."""
    if previous is None:
        return ""
    elapsed = datetime.fromisoformat(last["releve"]) - datetime.fromisoformat(previous["releve"])
    days = elapsed.total_seconds() / SECONDS_PER_DAY
    return f"{(int(last['vues']) - int(previous['vues'])) / days:.0f}/j" if days > 0 else ""


def summarize(publication: dict[str, str], readings: list[dict[str, str]]) -> dict[str, str]:
    """One table row: the publication's attributes, its latest reading and its recent pace."""
    ordered = sorted(readings, key=lambda row: row["releve"])
    last = ordered[-1]
    previous = ordered[-2] if len(ordered) > 1 else None
    return {
        "etat": last["etat"], "vues": last["vues"], "reel": publication["reel"], "format": publication["format"],
        "duree": f"{publication['duree_s']} s", "couverture": publication["couverture"],
        "age": age_label(publication["publie_le"], datetime.fromisoformat(last["releve"])),
        "rythme": pace_label(previous, last), "releve": last["releve"].replace("T", " "),
    }


def print_table(_: argparse.Namespace) -> None:
    """Print one Markdown table per audience, most viewed first, then the Reels never read."""
    publications = read_rows(PUBLICATIONS)
    readings = read_rows(READINGS)
    rows = []
    unread = []
    for publication in publications:
        own = [row for row in readings if row["id"] == publication["id"]]
        if own:
            rows.append(summarize(publication, own))
        else:
            unread.append(publication["id"])
    for state, title in STATES.items():
        group = sorted((row for row in rows if row["etat"] == state), key=lambda row: -int(row["vues"]))
        if not group:
            continue
        logger.info("\n### %s\n", title)
        logger.info("| Reel | Vues | Âge | Rythme | Format | Durée | Couverture | Relevé |\n| --- | --- | --- | --- | --- | --- | --- | --- |")
        for row in group:
            logger.info("| %s | %s | %s | %s | %s | %s | %s | %s |", row["reel"], row["vues"], row["age"], row["rythme"],
                        row["format"], row["duree"], row["couverture"], row["releve"])
    if unread:
        logger.info("\nSans relevé : %s", ", ".join(unread))


def non_follower_views(reading: dict[str, str]) -> int | None:
    """Views from non-followers: all of them for a trial Reel, None if a shared Reel has no audience split."""
    if reading["etat"] == "essai":
        return int(reading["vues"])
    if not reading["part_abonnes_pct"]:
        return None
    return round(int(reading["vues"]) * (1 - float(reading["part_abonnes_pct"]) / 100))


def rate_label(reading: dict[str, str], field: str) -> str:
    """Engagement per 1 000 views, or nothing if it was not read."""
    if not reading[field] or not int(reading["vues"]):
        return ""
    return f"{int(reading[field]) * RATE_BASE / int(reading['vues']):.1f}"


def print_reach(_: argparse.Namespace) -> None:
    """Rank every Reel on non-follower views, the one figure comparable between trial and shared Reels."""
    readings = read_rows(READINGS)
    ranked = []
    for publication in read_rows(PUBLICATIONS):
        own = sorted((row for row in readings if row["id"] == publication["id"]), key=lambda row: row["releve"])
        reach = non_follower_views(own[-1]) if own else None
        if reach is not None:
            ranked.append((reach, publication, own[-1]))
    logger.info("| Reel | Non-abonnés | État | Format | Durée | Couverture | J'aime/1000 | Comm./1000 | Enreg./1000 |")
    logger.info("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for reach, publication, last in sorted(ranked, key=lambda item: -item[0]):
        rates = " | ".join(rate_label(last, field) for field in RATE_FIELDS)
        logger.info("| %s | %s | %s | %s | %s s | %s | %s |", publication["reel"], reach, last["etat"],
                    publication["format"], publication["duree_s"], publication["couverture"], rates)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="ajouter un relevé")
    add.add_argument("id")
    add.add_argument("vues", type=int)
    add.add_argument("--at", required=True, help="date et heure du relevé, ex. 2026-11-05T11:44")
    add.add_argument("--etat", required=True, choices=sorted(STATES))
    for field in ACTION_FIELDS:
        add.add_argument(f"--{field}", type=int)
    add.add_argument("--part-abonnes", type=float, help="part des vues venues des abonnés, en %%")
    add.add_argument("--note", default="")
    add.set_defaults(handler=add_reading)
    table = commands.add_parser("table", help="afficher le dernier relevé de chaque Reel")
    table.set_defaults(handler=print_table)
    reach = commands.add_parser("portee", help="classer tous les Reels sur les vues de non-abonnés")
    reach.set_defaults(handler=print_reach)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        args.handler(args)
    except ValueError as error:
        logger.error("Erreur : %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
