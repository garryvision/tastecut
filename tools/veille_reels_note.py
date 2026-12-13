#!/usr/bin/env python3
"""Notes de reports/ pour la veille Reels : lit la liste des comptes suivis, écrit l'état de lecture et le rapport.

Module de tools/veille_reels.py, sans commande à lui. La liste vit dans profile/watched-accounts.md : une ligne de tableau par compte, `@` en première colonne, statut en dernière (`suivi`,
`proposé`, `à trier`, `écarté`). Seuls `suivi` et `proposé` sont lus. Le script ne récrit que les blocs entre
balises `<!-- veille_reels:… -->` ; le reste des notes (tri, fiches, décisions) n'est jamais touché.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

CONTENT = Path(__file__).resolve().parent.parent / "reports"
LIST_PATH = CONTENT.parent / "profile" / "watched-accounts.md"
REPORT_DIR = CONTENT / "Veille Reels"
LIST_SECTION = re.compile(r"^## Artistes suivis$(.*?)^## Comptes de conseils", re.M | re.S)
ACCOUNT_ROW = re.compile(r"^\| @([A-Za-z0-9_.]+) \|.*\| (suivi|proposé|à trier|écarté) \|\s*$", re.M)
READ_STATUSES = {"suivi", "proposé"}
CAPTION_LENGTH = 70

REPORT_HEAD = """---
date: {day}
type: audit
tags:
  - reels
  - instagram
  - veille
status: ACTIVE
source: "API Business Discovery, tools/veille_reels.py"
related:
  - "Comptes suivis - veille Reels"
  - "Veille Reels - systèmes, outils et architecture - recherche"
projet: MONTAGE IA
area: contenu
---

MOC : [[CONTENU]]
Source : API Business Discovery, `tools/veille_reels.py`
Projets : [[00 MONTAGE IA - Index|MONTAGE IA]]
Casquettes : [[CONTENT - casquette]]
Tags : #reels #instagram #veille
Date : {day}
***

# Veille Reels, semaine {week}

Reels des [[Comptes suivis - veille Reels|comptes suivis]] vus pour la première fois cette semaine à {threshold} fois
la médiane de leur compte ou plus. On copie la structure, jamais le contenu. Les meilleurs reçoivent une fiche de
structure plus bas ; une fiche retenue devient une carte Idées `#compte/artiste` du [[Content dashboard]].

<!-- veille_reels:rapport:debut -->
<!-- veille_reels:rapport:fin -->

## Fiches de structure

Format : hook dit et écrit des 3 premières secondes, plans, révélation, fin, durée, format ; preset le plus proche
(`tools/templates/presets.json`) et son étage du [[Funnel des Reels - découverte, relation, conversion|funnel]].
"""


def followed_accounts() -> list[str]:
    """Retourne les pseudos à lire (statut suivi ou proposé), dans l'ordre de la note."""
    match = LIST_SECTION.search(LIST_PATH.read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"section « Artistes suivis » introuvable dans {LIST_PATH.name}")
    return [name for name, status in ACCOUNT_ROW.findall(match.group(1)) if status in READ_STATUSES]


def replace_block(text: str, name: str, content: str) -> str:
    """Remplace le contenu entre les balises du bloc `name`."""
    start, end = f"<!-- veille_reels:{name}:debut -->", f"<!-- veille_reels:{name}:fin -->"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError(f"balises du bloc {name} absentes ou en double")
    head, rest = text.split(start)
    _, tail = rest.split(end)
    return f"{head}{start}\n{content.strip()}\n{end}{tail}"


def thousands(value: float) -> str:
    """Écrit un nombre entier avec une espace pour les milliers."""
    return f"{value:,.0f}".replace(",", " ")


def state_table(summaries: list[dict], day: str) -> str:
    """Tableau de l'état de lecture de chaque compte lu."""
    lines = [f"Relevé du {day}. Médiane sur les 30 derniers Reels de plus de trois jours.", "",
             "| Compte | Lecture | Abonnés | Reels lus | Médiane | Métrique | Dernier Reel |", "|---|---|---|---|---|---|---|"]
    for item in summaries:
        median = thousands(item["median"]) if item.get("median") else "—"
        followers = thousands(item["followers"]) if item.get("followers") is not None else ""
        lines.append(f"| @{item['username']} | {item['lecture']} | {followers} | {item.get('reels', '')} | {median} "
                     f"| {item.get('metric', '')} | {item.get('last', '')} |")
    return "\n".join(lines)


def write_state(summaries: list[dict], day: str) -> None:
    """Récrit le bloc d'état de la liste des comptes."""
    text = LIST_PATH.read_text(encoding="utf-8")
    LIST_PATH.write_text(replace_block(text, "etat", state_table(summaries, day)), encoding="utf-8")


def caption_line(caption: str) -> str:
    """Première ligne de la légende, sans caractère qui casse un tableau."""
    first = (caption or "").strip().split("\n")[0].replace("|", "/")
    return first[:CAPTION_LENGTH] + ("…" if len(first) > CAPTION_LENGTH else "")


def outlier_table(rows: list[dict], own_account: str) -> str:
    """Tableau des outliers de la semaine, les tiens à part, triés par score."""
    def table(selection: list[dict]) -> list[str]:
        out = ["| Score | Compte | Vues (ou likes) | Médiane | Publié | Reel | Légende |", "|---|---|---|---|---|---|---|"]
        for row in sorted(selection, key=lambda r: -float(r["score"])):
            unit = "" if row["metrique"] == "vues" else " likes"
            out.append(f"| ×{float(row['score']):.1f} | @{row['compte']} | {thousands(float(row['valeur']))}{unit} "
                       f"| {thousands(float(row['mediane']))} | {row['publie_le']} | [lien]({row['lien']}) "
                       f"| {caption_line(row['legende'])} |")
        return out
    others = [r for r in rows if r["compte"] != own_account]
    own = [r for r in rows if r["compte"] == own_account]
    lines = ["## Outliers des comptes suivis", ""]
    lines += table(others) if others else ["Aucun nouveau Reel au-dessus du seuil."]
    lines += ["", "## Tes propres outliers", ""]
    lines += table(own) if own else ["Aucun nouveau Reel au-dessus du seuil."]
    return "\n".join(lines)


def report_path(day: date) -> Path:
    """Note de la semaine ISO du jour donné."""
    year, week, _ = day.isocalendar()
    return REPORT_DIR / f"Veille Reels - {year}-S{week:02d}.md"


def write_report(rows: list[dict], day: date, threshold: float, own_account: str) -> Path:
    """Crée ou met à jour la note de la semaine ; seul le bloc du rapport est récrit."""
    path = report_path(day)
    year, week, _ = day.isocalendar()
    if path.exists():
        text = path.read_text(encoding="utf-8")
    else:
        text = REPORT_HEAD.format(day=day.isoformat(), week=f"{year}-S{week:02d}", threshold=f"{threshold:g}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(replace_block(text, "rapport", outlier_table(rows, own_account)), encoding="utf-8")
    return path
