#!/usr/bin/env python3
"""Montage registry compiled from the REVIEW.md files: the learning edge of the editing loop.

Each montage declares its state in a short front matter at the top of its REVIEW.md (reel, statut, versions,
v01_postable, valide_le). This script reads them all, computes the two goal metrics of the roadmap (share of
v01 postable, versions per validated Reel) and rewrites the registry block of ROADMAP.md between
its markers. The roadmap is never edited by hand there: update the REVIEW.md, then run this script.

    python3 -I tools/registre.py            # rewrite the block in the roadmap
    python3 -I tools/registre.py --check    # exit 1 if the roadmap is stale or a REVIEW.md lacks its front matter
    python3 -I tools/registre.py --causes   # refused versions grouped by cause, montage by montage

Why each version was refused (13 December 2026, the creator asked to know which rules really help): the optional field
`refus: v01 technique,moment-mort; v02 comprehension` of the front matter gives one or more codes of
retours.CAUSES (the families of tools/retours.py) per refused version.
tools/revue.py fills it with --cause when it files a verdict « correction » or « refaire ». After a month, a cause
that never comes back says which rules can go to the reference notes, and a frequent one says where to add a check.
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from ecriture_partagee import locked_edit  # noqa: E402
from retours import CAUSES, parse_refusals  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EDITS = ROOT / "edits"
ROADMAP = Path(__file__).resolve().parent.parent / "ROADMAP.md"
START = "<!-- registre:début -->"
END = "<!-- registre:fin -->"
FIELDS = ("reel", "statut", "versions", "v01_postable", "valide_le")
STATUTS = {"validé", "rejeté", "en cours"}
TARGET_V01 = 0.5             # roadmap goal: at least one v01 postable out of two
TARGET_VERSIONS = 2.0        # roadmap goal: two versions per validated Reel at most
SKIP_PREFIXES = ("_",)       # gabarit and look trials
SKIP_SUFFIXES = ("-couvertures",)

logger = logging.getLogger("registre")


def front_matter(path: Path) -> dict[str, str] | None:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    meta = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip('"')
    return meta


def tracked(folder: Path) -> bool:
    return not folder.name.startswith(SKIP_PREFIXES) and not folder.name.endswith(SKIP_SUFFIXES)


def collect() -> tuple[list[dict], list[str]]:
    """Montages with a valid front matter, and the problems found (missing or malformed)."""
    rows, problems = [], []
    for review in sorted(EDITS.glob("*/REVIEW.md")):
        folder = review.parent
        if not tracked(folder):
            continue
        meta = front_matter(review)
        if meta is None:
            if "Retours du créateur" in review.read_text(encoding="utf-8"):
                problems.append(f"{folder.name} : retours présents, pas d'en-tête de registre")
            continue
        missing = [f for f in FIELDS if f not in meta]
        if missing or meta.get("statut") not in STATUTS or not meta.get("versions", "").isdigit():
            problems.append(f"{folder.name} : en-tête incomplet ou invalide ({', '.join(missing) or meta.get('statut')})")
            continue
        unknown = [c for codes in parse_refusals(meta.get("refus", "")).values() for c in codes if c not in CAUSES]
        if unknown:
            problems.append(f"{folder.name} : cause de refus inconnue ({', '.join(unknown)})")
        rows.append({**meta, "dossier": folder.name})
    rows.sort(key=lambda r: (r["valide_le"] or "9999", r["dossier"]))
    return rows, problems


def fr(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def summary(rows: list[dict]) -> str:
    validated = [r for r in rows if r["statut"] == "validé"]
    others = [r for r in rows if r["statut"] != "validé"]
    if not validated:
        return "Aucun montage validé."
    postable = sum(1 for r in validated if r["v01_postable"] == "oui")
    mean_versions = sum(int(r["versions"]) for r in validated) / len(validated)
    share = postable / len(validated)
    return (f"**v01 postables : {postable} sur {len(validated)}** montages validés ({share * 100:.0f} %), "
            f"cible ≥ {TARGET_V01 * 100:.0f} %. **Versions par Reel validé : {fr(mean_versions)}** en moyenne, "
            f"cible ≤ {fr(TARGET_VERSIONS, 0)}. Rejetés ou en cours : {len(others)}.")


def cause_counts(rows: list[dict]) -> tuple[dict[str, int], int, int]:
    """Refused versions per cause, versions with a noted cause, refused versions in all (shown minus validated)."""
    counts = {code: 0 for code in CAUSES}
    noted = refused = 0
    for r in rows:
        refusals = parse_refusals(r.get("refus", ""))
        noted += len(refusals)
        refused += int(r["versions"]) - (1 if r["statut"] == "validé" else 0)
        for codes in refusals.values():
            for code in codes:
                counts[code] = counts.get(code, 0) + 1
    return counts, noted, refused


def causes_line(rows: list[dict]) -> str:
    counts, noted, refused = cause_counts(rows)
    if not noted:
        return "**Causes de refus** : aucune notée pour l'instant (`tools/revue.py retour … --cause`)."
    ranked = ", ".join(f"{code} {n}" for code, n in sorted(counts.items(), key=lambda kv: -kv[1]) if n)
    return f"**Causes de refus** ({noted} versions refusées notées sur {max(refused, noted)}) : {ranked}."


def show_causes(rows: list[dict]) -> None:
    for code, label in CAUSES.items():
        hits = [f"{r['dossier']} {v}" for r in rows for v, codes in parse_refusals(r.get("refus", "")).items()
                if code in codes]
        logger.info(f"{code} ({label}) : {len(hits)}" + (f"\n  " + "\n  ".join(hits) if hits else ""))
    logger.info(causes_line(rows))


def block(rows: list[dict]) -> str:
    lines = [START,
             "*Calculé par `tools/registre.py` depuis l'en-tête des `REVIEW.md` : ne pas éditer à la main.*",
             "", summary(rows), "", causes_line(rows), "",
             "| Montage | Preset | Statut | Versions | v01 postable | Validé | Dossier |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        lines.append(f"| {r['reel']} | {r.get('preset', '')} | {r['statut']} | {r['versions']} | {r['v01_postable']} | "
                     f"{r['valide_le']} | `edits/{r['dossier']}` |")
    lines.append(END)
    return "\n".join(lines)


def replace_block(text: str, new: str) -> str:
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(text):
        raise SystemExit(f"marqueurs {START} … {END} absents de {ROADMAP}")
    return pattern.sub(lambda _: new, text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="ne rien écrire, sortir en erreur si la roadmap est périmée")
    parser.add_argument("--causes", action="store_true", help="afficher les versions refusées par cause, sans rien écrire")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    rows, problems = collect()
    if args.causes:
        show_causes(rows)
        return
    for p in problems:
        logger.warning(f"ATTENTION {p}")
    current = ROADMAP.read_text(encoding="utf-8")
    updated = replace_block(current, block(rows))
    logger.info(summary(rows))
    if args.check:
        stale = updated != current
        if stale:
            logger.warning("ATTENTION roadmap périmée : lancer tools/registre.py")
        sys.exit(1 if stale or problems else 0)
    if updated != current:
        # under the shared lock, on the text read again: a journal line added by another tab meanwhile is kept
        locked_edit(ROADMAP, lambda text: replace_block(text, block(rows)))
        logger.info(f"registre réécrit : {ROADMAP.name}")
    else:
        logger.info("registre déjà à jour")


if __name__ == "__main__":
    main()
