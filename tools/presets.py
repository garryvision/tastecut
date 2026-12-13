#!/usr/bin/env python3
"""Editing presets: which video to make from what was filmed, and what each preset has given so far.

The catalogue is tools/templates/presets.json. Each montage names its preset in the `preset` field of its
REVIEW.md header; a new kind of video starts as `a_tester`, and only the creator moves a preset to `valide`.

    python3 -I tools/presets.py list     # triggers, layouts, length and status of every preset
    python3 -I tools/presets.py bilan    # versions and postable v01 per preset, from the REVIEW.md headers
    python3 -I tools/presets.py matiere bloc-2026-11-10    # start review/<bloc>/MATIERE.md for orchestration
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from registre import collect, front_matter
from etages import ROOT, fmt, median

CATALOGUE = Path(__file__).resolve().parent / "templates/presets.json"
MATERIAL_TEMPLATE = CATALOGUE.parent / "matiere.md"
REVIEW = CATALOGUE.parent.parent.parent / "review"
BLOC_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
NO_PRESET = "aucun"
MAX_PRESETS = 15  # the creator, 8 November 2026: merge into a variant rather than go past this
CONTROL_RULE = 0

logger = logging.getLogger("presets")


def load_presets() -> dict[str, dict]:
    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    return {preset["id"]: preset for preset in catalogue["presets"]}


def allowed_range(preset: dict, key: str) -> tuple[int, int]:
    """Widest range across a preset and its variants."""
    spans = [preset[key]] + [variant[key] for variant in preset.get("variantes", []) if key in variant]
    return min(span[0] for span in spans), max(span[1] for span in spans)


def catalogue_problems() -> list[str]:
    count = len(load_presets())
    return [] if count <= MAX_PRESETS else [f"{count} presets, plafond de {MAX_PRESETS} : fusionner avant d'ajouter"]


def check_preset(project: Path, shots: list[dict], out: list[tuple]) -> None:
    """Warn, never block, when a montage leaves its preset's range: a preset is a starting point."""
    review = project / "REVIEW.md"
    meta = front_matter(review) if review.exists() else None
    if meta is None:
        return
    name = meta.get("preset")
    if not name:
        out.append(("ATTENTION", CONTROL_RULE, "pas de preset dans l'en-tête du REVIEW.md"))
        return
    if name == NO_PRESET:
        return
    preset = load_presets().get(name)
    if preset is None:
        out.append(("ATTENTION", CONTROL_RULE, f"preset inconnu : {name}"))
        return
    duration = sum(shot["dur"] for shot in shots)
    low, high = allowed_range(preset, "plans")
    if not low <= len(shots) <= high:
        out.append(("ATTENTION", CONTROL_RULE, f"{len(shots)} plans, le preset {name} en prévoit {low} à {high}"))
    low, high = allowed_range(preset, "duree_s")
    if not low <= duration <= high:
        out.append(("ATTENTION", CONTROL_RULE, f"{duration:.1f} s, le preset {name} prévoit {low} à {high} s"))


def show_list() -> None:
    for preset in load_presets().values():
        logger.info(f"{preset['id']} [{preset['statut']}] {preset['etage']}, {preset['duree_s'][0]}-{preset['duree_s'][1]} s, "
                    f"{preset['plans'][0]}-{preset['plans'][1]} plans, {' / '.join(preset['mises_en_page'])}")
        logger.info(f"    quand : {preset['quand']}")
        for variant in preset.get("variantes", []):
            logger.info(f"    variante {variant['id']} [{variant['statut']}] : {variant['quand']}")


def show_bilan() -> None:
    rows, _ = collect()
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row.get("preset") or NO_PRESET].append(row)
    published = published_by_preset()
    logger.info("| Preset | Montages | Validés | v01 postables | Versions (validés) | Publiés | Vues médianes | Saut médian % |\n"
                "| --- | --- | --- | --- | --- | --- | --- | --- |")
    for name, members in sorted(groups.items()):
        validated = [row for row in members if row["statut"] == "validé"]
        postable = sum(1 for row in validated if row["v01_postable"] == "oui")
        mean = sum(int(row["versions"]) for row in validated) / len(validated) if validated else 0
        reels = published.get(name, [])
        views, skip = median([r["vues"] for r in reels]), median([r["saut"] for r in reels])
        logger.info(f"| {name} | {len(members)} | {len(validated)} | {postable} | {mean:.1f} | {len(reels)} | {fmt(views)} | {fmt(skip)} |")
    logger.info("Publiés : Reels de plus de 48 h relevés par l'API (tools/etages.py) ; un preset se juge sur l'étage visé, pas sur les vues seules.")


def published_by_preset() -> dict[str, list[dict]]:
    """Published Reels (tools/etages.py) grouped by the preset of their montage; the vertical takes its landscape's preset."""
    from etages import judged_reels
    grouped: dict[str, list[dict]] = defaultdict(list)
    for reel in judged_reels():
        grouped[montage_preset(reel.get("montage", "")) or NO_PRESET].append(reel)
    return grouped


def montage_preset(slug: str) -> str | None:
    """Preset declared in the REVIEW.md of a montage folder, or of its landscape original for a vertical."""
    for folder in (slug, slug.removesuffix("-vertical")):
        review = ROOT / "edits" / folder / "REVIEW.md" if folder else None
        meta = front_matter(review) if review and review.exists() else None
        if meta and meta.get("preset"):
            return meta["preset"]
    return None


def create_material_sheet(bloc: str) -> int:
    """Start the orchestration sheet of a block of rushes, never overwriting one that exists."""
    if not BLOC_PATTERN.fullmatch(bloc):
        logger.error("Nom de bloc attendu : minuscules, chiffres et tirets, par exemple bloc-2026-11-10")
        return 1
    path = REVIEW / bloc / "MATIERE.md"
    if path.exists():
        logger.error("La fiche existe déjà, rien n'est écrasé : %s", path)
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(MATERIAL_TEMPLATE.read_text(encoding="utf-8").replace("{name}", bloc), encoding="utf-8")
    logger.info("Fiche créée : %s", path)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("list", "bilan", "matiere"))
    parser.add_argument("bloc", nargs="?", help="pour matiere : dossier du bloc dans review/")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.action == "matiere":
        if not args.bloc:
            parser.error("matiere demande le nom du bloc")
        return create_material_sheet(args.bloc)
    if args.action == "list":
        show_list()
    else:
        show_bilan()
    return 0


if __name__ == "__main__":
    sys.exit(main())
