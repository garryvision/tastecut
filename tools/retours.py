#!/usr/bin/env python3
"""The creator's feedback as data (chantier B3, 13 December 2026): is the system learning?

Reads the « Retour(s) du créateur » sections of every edits/*/REVIEW.md (table rows and quoted lines), keeps the
exact words, and sorts each remark into families by keywords. Writes review/retours.jsonl (one remark per line:
montage, date of the section, version when the row names one, families, quote, file and line) and prints the
count per family and month. A family that keeps coming back after its rule was written is a rule nobody applies.

    python3 -I tools/retours.py              # rewrite review/retours.jsonl and print the summary
    python3 -I tools/retours.py --famille comprehension   # the quotes of one family

Families (keywords, a first sorting to correct by reading; a remark can be in several, « a-classer » if none):
comprehension, moment-mort, choix-plan, technique, gout, vues, positif.

The same families are the causes of a refused version (CAUSES, 13 December 2026): tools/revue.py --cause writes them
in the `refus` field of the REVIEW.md front matter (`refus: v01 technique,moment-mort; v02 comprehension`). A remark of
a version with a noted cause takes that cause instead of the keywords ("classement": "verdict"), so the count of
the families becomes exact from then on; registre.py adds the causes to the roadmap registry.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "review/retours.jsonl"
SECTION = re.compile(r"^#{2,3} .*(Retour|retour)s? (de|du) créateur", re.M)
DATE = re.compile(r"(\d{1,2})(?:er)? (janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)(?: (\d{4}))?")
ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
VERSION = re.compile(r"\bv(\d{2})\b")
QUOTE = re.compile(r"«\s*(.+?)\s*»")
MONTHS = {m: i for i, m in enumerate(("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
                                       "septembre", "octobre", "novembre", "décembre"), start=1)}
FAMILIES = {
    "comprehension": ("contexte", "comprend", "mélang", "ordre", "œuvre", "oeuvre", "ironi", "pourquoi", "what de fuck",
                      "dans le cadre", "on sait pas", "sens", "cohérence", "coherence", "propos", "bizarre"),
    "moment-mort": ("timelapse", "time lapse", "ça dure", "trop long", "longtemps", "chiant", "quitter", "attention",
                    "il se passe plus rien", "perte", "pour rien", "on s'en fout", "raccourcir", "racourcir",
                    "rapide", "vide", "enlever"),
    "choix-plan": ("le plan", "ce plan", "plan que", "b-roll", "selec", "sélec", "rush", "plan de fin", "craquelure"),
    "technique": ("coupé", "coupe", "mot", "sous-titre", "sautent", "retard", "bande", "centré", "écrit", "flou",
                  "son ", "fluide", "point d'entrée", "recadrer", "cadre"),
    "gout": ("musique", "texte", "police", "fondu", "noir", "minimaliste", "sourire", "couleur", "look", "plus grosse", "fond blanc", "titre"),
    "vues": ("vues", "dynamique", "hook", "accroche", "variante", "efficient"),
    "positif": ("cool", "top", "valide", "j'aime bien", "super", "intéressant", "marche bien", "ok"),
}
CAUSES = {  # why a version was refused: the families above except positif, one place for every tool
    "comprehension": "la matière mal comprise : œuvre, ordre, ton, contexte, angle",
    "moment-mort": "un passage où l'on décroche : timelapse, longueur, rien ne se passe",
    "choix-plan": "un plan faible ou mal placé, un meilleur plan disponible",
    "technique": "précision : coupe, mot coupé, son, sous-titre, cadre, flou",
    "gout": "habillage : musique, texte, police, couleur, transition",
    "vues": "portée : accroche, ouverture, dynamisme",
}
DEFAULT_YEAR = 2026

logger = logging.getLogger("retours")


def section_date(heading: str, fallback: str | None) -> str | None:
    iso = ISO_DATE.search(heading)
    if iso:
        return f"{iso.group(1)}-{iso.group(2)}-{iso.group(3)}"
    m = DATE.search(heading)
    if m:
        return f"{m.group(3) or DEFAULT_YEAR}-{MONTHS[m.group(2)]:02d}-{int(m.group(1)):02d}"
    return fallback


def parse_refusals(value: str) -> dict[str, list[str]]:
    """« v01 technique,gout; v02 vues » -> {"v01": ["technique", "gout"], "v02": ["vues"]}."""
    out: dict[str, list[str]] = {}
    for part in filter(None, (p.strip() for p in (value or "").split(";"))):
        version, _, codes = part.partition(" ")
        out[version] = [c.strip() for c in codes.split(",") if c.strip()]
    return out


def add_refusal(value: str, version: str, causes: list[str]) -> str:
    """The `refus` field with the causes of one more refused version (a version filed again is replaced)."""
    unknown = [c for c in causes if c not in CAUSES]
    if unknown:
        raise ValueError(f"cause inconnue : {', '.join(unknown)} (codes : {', '.join(CAUSES)})")
    refusals = parse_refusals(value)
    refusals[version] = list(dict.fromkeys(causes))
    return "; ".join(f"{v} {','.join(codes)}" for v, codes in sorted(refusals.items()))


def noted_refusals(text: str) -> dict[str, list[str]]:
    head = re.match(r"---\n(.*?)\n---", text, re.S)
    field = re.search(r"^refus:(.*)$", head.group(1), re.M) if head else None
    return parse_refusals(field.group(1).strip()) if field else {}


def families(text: str) -> list[str]:
    low = text.lower()
    found = [name for name, words in FAMILIES.items() if any(w in low for w in words)]
    return found or ["a-classer"]


BULLET_FEEDBACK = re.compile(r"^- (\d{1,2}(?:er)? \w+|v\d{2}|\d{4}-\d{2}-\d{2})")


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def remark_of(line: str, feedback_col: int | None) -> str | None:
    """The creator's words in a line: a quote block, a dated bullet, or the « Retour » column of a table."""
    if line.startswith(">"):
        quotes = QUOTE.findall(line)
        return " […] ".join(quotes) if quotes else line.lstrip("> ").strip() or None
    if line.startswith("- ") and BULLET_FEEDBACK.match(line):
        quotes = QUOTE.findall(line)
        return " […] ".join(quotes) if quotes else None
    if line.startswith("|") and feedback_col is not None:
        row = cells(line)
        cell = row[feedback_col].strip() if feedback_col < len(row) else ""
        cell = cell[1:-1].strip() if cell.startswith("«") and cell.endswith("»") else cell
        return cell if len(cell) > 3 else None
    return None


def remarks_of(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines, out, noted = text.split("\n"), [], noted_refusals(text)
    for start in (m.start() for m in SECTION.finditer(text)):
        first = text.count("\n", 0, start)
        date, feedback_col = section_date(lines[first], None), None
        for number in range(first + 1, len(lines)):
            line = lines[number]
            if line.startswith("## ") or (line.startswith("### ") and SECTION.match(line)):
                break
            nxt = lines[number + 1] if number + 1 < len(lines) else ""
            if line.startswith("|") and nxt.startswith("| ---"):   # a table header: find its feedback column
                feedback_col = next((i for i, c in enumerate(cells(line)) if "retour" in c.lower()), None)
                continue
            if line.startswith("| ---"):
                continue
            if not line.startswith("|"):
                feedback_col = None if not line.strip() == "" else feedback_col
            date = section_date(line, date) if line.startswith(("- ", "### ")) else date
            remark = remark_of(line, feedback_col)
            if remark:
                version = VERSION.search(line)
                name = f"v{version.group(1)}" if version else None
                verdict = noted.get(name) if name else None
                out.append({"montage": path.parent.name, "date": date, "version": name,
                            "familles": verdict or families(remark), "classement": "verdict" if verdict else "mots-clés",
                            "citation": remark,
                            "source": f"{path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}:{number + 1}"})
    return out


def collect() -> list[dict]:
    rows = []
    for path in sorted((ROOT / "edits").glob("*/REVIEW.md")):
        rows += remarks_of(path)
    return rows


def summary(rows: list[dict]) -> list[str]:
    by_month: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        for family in row["familles"]:
            by_month[(row["date"] or "inconnue")[:7]][family] += 1
    names = list(FAMILIES) + ["a-classer"]
    lines = ["mois     " + "".join(f"{n[:12]:>14}" for n in names)]
    for month in sorted(by_month):
        lines.append(f"{month:<9}" + "".join(f"{by_month[month][n]:>14}" for n in names))
    rule_existed = sum(1 for p in (ROOT / "edits").glob("*/REVIEW.md")
                       if "la règle existait" in p.read_text(encoding="utf-8", errors="replace"))
    lines.append(f"{len(rows)} remarques ; REVIEW.md où une faute est notée « la règle existait déjà » : {rule_existed}")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--famille", help="afficher les citations d'une famille")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    rows = collect()
    with OUT.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    if args.famille:
        for row in rows:
            if args.famille in row["familles"]:
                logger.info(f"{row['date']} {row['montage']} {row['version'] or ''} : {row['citation'][:200]}")
        return 0
    for line in summary(rows):
        logger.info(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
