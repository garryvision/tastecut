#!/usr/bin/env python3
"""Bilan Instagram de la semaine, écrit dans reports/ à partir des relevés de review/.

    /usr/bin/python3 -I tools/ig_hebdo.py                 # bilan du dernier dimanche, s'il manque
    /usr/bin/python3 -I tools/ig_hebdo.py --jour 2026-11-22 --force

Appelé aussi par ig_stats.py après chaque relevé réussi : le bilan du dimanche s'écrit une seule fois,
au premier relevé du dimanche ou des jours suivants. Chiffres et constats seulement, aucun conseil.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, timedelta
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I retire le dossier du script du chemin d'import.

import ig_hebdo_data as data  # noqa: E402

FOLDER = Path(__file__).resolve().parent.parent / "reports" / "instagram-weekly"
TOP_COUNT = 3
TITLE_LENGTH = 60
STATES = {"essai": "essai", "partage": "partagé"}

logger = logging.getLogger("ig_hebdo")


def last_sunday(today: date) -> date:
    return today - timedelta(days=(today.weekday() + 1) % 7)


def note_path(bilan_day: date) -> Path:
    return FOLDER / f"Bilan Instagram {bilan_day.isoformat()}.md"


def fr(day: date) -> str:
    return day.strftime("%d/%m")


def number(value: int | None) -> str:
    return "non mesuré" if value is None else f"{value:,}".replace(",", " ")


def signed(value: int | None) -> str:
    return "non mesuré" if value is None else f"{value:+,}".replace(",", " ")


def title(reel: dict) -> str:
    text = reel["titre"][:TITLE_LENGTH] or f"Reel du {reel['publie_le']}"
    return f"[{text.replace('|', '/').replace('[', '(').replace(']', ')')}]({reel['lien']})"


def net(week: data.Week) -> int | None:
    if week.followers_start is None or week.followers_end is None:
        return None
    return week.followers_end - week.followers_start


def reference(past: list[data.Week], pick, show=number) -> tuple[str, str]:
    """Valeur de la semaine précédente et médiane des semaines précédentes connues."""
    values = [pick(week) for week in past if pick(week) is not None]
    previous = pick(past[0]) if past else None
    middle = show(round(median(values))) if len(values) >= 2 else "pas assez d'historique"
    return show(previous), middle


def summary_table(week: data.Week, past: list[data.Week]) -> str:
    rows = [("Vues gagnées par les Reels mesurés", lambda w: w.views_gained),
            ("Reels publiés", lambda w: sum(reel["nouveau"] for reel in w.reels)),
            ("Abonnés gagnés", lambda w: w.gained), ("Abonnés partis", lambda w: w.lost),
            ("Solde d'abonnés", net), ("Portée cumulée jour par jour", lambda w: w.reach)]
    lines = ["| Mesure | Cette semaine | Semaine d'avant | Médiane des semaines d'avant |", "| --- | --- | --- | --- |"]
    for label, pick in rows:
        show = signed if pick is net else number
        previous, middle = reference(past, pick, show)
        current = show(pick(week))
        lines.append(f"| {label} | {current} | {previous} | {middle} |")
    return "\n".join(lines)


def reel_table(reels: list[dict], with_state: bool) -> str:
    head = "| Publié le | Reel | Vues gagnées | Vues au total |" + (" État |" if with_state else "")
    lines = [head, "| --- | --- | --- | --- |" + (" --- |" if with_state else "")]
    for reel in reels:
        state = f" {STATES.get(reel['etat'], 'inconnu')} |" if with_state else ""
        lines.append(f"| {reel['publie_le']} | {title(reel)} | {number(reel['gagnees'])} | {number(reel['vues'])} |{state}")
    return "\n".join(lines)


def percent_change(current: int, previous: int) -> str:
    return f"{round((current - previous) / previous * 100):+d} %" if previous else "sans base de comparaison"


def findings(week: data.Week, past: list[data.Week]) -> list[str]:
    lines = []
    if week.views_gained and past and past[0].views_gained:
        lines.append(f"Vues gagnées : {number(week.views_gained)}, contre {number(past[0].views_gained)} la semaine "
                     f"d'avant ({percent_change(week.views_gained, past[0].views_gained)}).")
    if week.views_gained:
        new = sum(reel["gagnees"] for reel in week.reels if reel["nouveau"])
        lines.append(f"Les Reels publiés dans la semaine font {round(new / week.views_gained * 100)} % des vues gagnées ; "
                     "le reste vient de Reels plus anciens.")
        top = week.reels[0]
        lines.append(f"Reel le plus porteur : « {top['titre'][:TITLE_LENGTH] or top['publie_le']} », "
                     f"{round(top['gagnees'] / week.views_gained * 100)} % des vues gagnées de la semaine.")
    if net(week) is not None and week.gained is not None and week.lost is not None:
        lines.append(f"Abonnés : {number(week.followers_start)} au {fr(week.start)}, {number(week.followers_end)} au "
                     f"{fr(week.end + timedelta(days=1))} ({number(week.gained)} arrivées, {number(week.lost)} départs).")
    return lines


def front_matter(week: data.Week, bilan_day: date) -> str:
    return f"""---
date: {bilan_day.isoformat()}
type: audit
tags: [instagram, statistiques, bilan-hebdo]
status: ACTIVE
source: "relevés de l'API officielle d'Instagram, tools/ig_hebdo.py"
related:
  - "[[Statistiques Instagram]]"
  - "[[Publication des Reels et statistiques par l'API]]"
projet: MONTAGE IA
area: contenu
---

MOC : [[CONTENU]]
Source : relevés de l'API officielle d'Instagram, `tools/ig_hebdo.py`
Projets : [[01 MONTAGE IA - Roadmap|MONTAGE IA]]
Casquettes : [[CONTENT - casquette]]
Tags : #instagram #statistiques
Date : {bilan_day.isoformat()}
***

# Bilan Instagram du {fr(week.start)} au {fr(week.end)}

Note écrite par le relevé du dimanche ; la régénérer plutôt que la modifier à la main. Chiffres de chaque Reel : [[Statistiques Instagram]].
"""


def limits(week: data.Week) -> str:
    lines = ["## Limites", "",
             "- Vues gagnées : écart entre la dernière valeur connue de chaque Reel au début et à la fin de la semaine, "
             f"à {data.TOLERANCE_DAYS} jour près.",
             f"- {week.unmeasured} Reels anciens n'ont pas de relevé près des deux bornes et ne sont pas comptés : "
             "le Worker ne relève que les Reels des 14 derniers jours, le relevé complet demande le Mac allumé.",
             "- Portée cumulée : somme des portées quotidiennes, un même compte est compté chaque jour où il voit un contenu.",
             "- Vues d'un Reel en essai et d'un Reel partagé ne viennent pas du même public."]
    if week.missing_days:
        lines.append(f"- Jours sans aucun relevé de Reels : {', '.join(fr(day) for day in week.missing_days)}.")
    return "\n".join(lines) + "\n"


def render(week: data.Week, past: list[data.Week], bilan_day: date) -> str:
    parts = [front_matter(week, bilan_day), "## Constats\n", *[f"- {line}" for line in findings(week, past)],
             "", "## La semaine en chiffres\n", summary_table(week, past), ""]
    new = [reel for reel in week.reels if reel["nouveau"]]
    if new:
        parts += ["## Reels publiés dans la semaine\n", reel_table(sorted(new, key=lambda r: r["publie_le"]), True), ""]
    if week.reels:
        parts += [f"## Les {TOP_COUNT} Reels qui ont gagné le plus de vues\n", reel_table(week.reels[:TOP_COUNT], False), ""]
    parts += [limits(week), "## Liens :\n", "- [[Statistiques Instagram]]", "- [[Publication des Reels et statistiques par l'API]]", ""]
    return "\n".join(parts)


def write_bilan(bilan_day: date, force: bool = False) -> Path | None:
    """Écrit le bilan de la semaine qui finit la veille du jour donné ; ne réécrit pas un bilan existant sans force."""
    path = note_path(bilan_day)
    if path.exists() and not force:
        return None
    sources = data.load_sources()
    content = render(data.compute_week(sources, bilan_day), data.history(sources, bilan_day), bilan_day)
    FOLDER.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)
    logger.info("Bilan écrit : %s", path.name)
    return path


def write_due(today: date) -> Path | None:
    """Appelé après chaque relevé : écrit le bilan du dernier dimanche s'il manque."""
    return write_bilan(last_sunday(today))


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Bilan Instagram de la semaine.")
    parser.add_argument("--jour", type=date.fromisoformat, help="jour du bilan (un dimanche), par défaut le dernier")
    parser.add_argument("--force", action="store_true", help="réécrire un bilan existant")
    args = parser.parse_args()
    bilan_day = args.jour or last_sunday(date.today())
    try:
        path = write_bilan(bilan_day, args.force)
    except (OSError, ValueError, KeyError):
        logger.exception("Bilan impossible.")
        return 1
    if path is None:
        logger.info("Bilan du %s déjà écrit : --force pour le refaire.", bilan_day.isoformat())
    return 0


if __name__ == "__main__":
    sys.exit(main())
