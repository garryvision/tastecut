#!/usr/bin/env python3
"""What the creator does with the proposed descriptions (chantier E2, 13 December 2026): learn their voice from their rewrites.

For each Reel note (reels/<day>/) with proposals (`**★ 1.**` = preselected) and Instagram links,
the published text is read from the Instagram readings (review/reels-api-stats.csv, `titre` = first line of the
caption) and compared with every proposal's first line: which proposal was used, whether the preselected one, and
whether it went out as written. The readings keep only the start of the caption: everything is compared on that
start, so length and the end of the text cannot be judged. Rewrites are described by simple features (quote, first
person, emoji, hashtag or mention, question); a feature seen in at least MIN_CASES rewrites is printed as a hypothesis for the skill
`reel-description`. It stays a hypothesis until the creator decides (rule « ressenti, pas règle »).

    python3 -I tools/descriptions.py                # table and hypotheses; writes review/descriptions-bilan.md
"""

from __future__ import annotations

import csv
import logging
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = Path(__file__).resolve().parent.parent / "reels"
STATS = ROOT / "review/reels-api-stats.csv"
OUT = ROOT / "review/descriptions-bilan.md"
PROPOSAL = re.compile(r"^\*\*(★)?\s*(?:✔\s*)?(\d)\.\*\*", re.M)
LINK = re.compile(r"https://www\.instagram\.com/reel/[\w-]+/?")
AS_IS = 0.9            # first lines this close: published as proposed
USED = 0.5             # below, the published text is not one of the proposals
MIN_CASES = 2
EMOJI = re.compile(r"[\U0001F300-\U0001FAFF☀-➿]")
FEATURES = {
    "citation « »": lambda p, t: "«" in t and "«" not in p,
    "première personne": lambda p, t: bool(re.search(r"\b(je|j'|mes|mon|ma)\b", t.lower())) and not re.search(r"\b(je|j'|mes|mon|ma)\b", p.lower()),
    "émoji": lambda p, t: bool(EMOJI.search(t)) and not EMOJI.search(p),
    "hashtag ou mention": lambda p, t: bool(re.search(r"[#@]\w", t)) and not re.search(r"[#@]\w", p),
    "question": lambda p, t: "?" in t and "?" not in p,
}

logger = logging.getLogger("descriptions")


def proposals(text: str) -> list[dict]:
    """Each proposal's number, preselection mark and first line of text (the quote block after its heading)."""
    out = []
    for match in PROPOSAL.finditer(text):
        after = text[match.end():].split("\n")
        quote = next((line[1:].strip() for line in after if line.startswith(">")), "")
        label = after[0].strip().split(".")[0][:60] if after else ""
        out.append({"num": int(match.group(2)), "pre": bool(match.group(1)), "texte": quote.split("\n")[0], "genre": label})
    return out


def published_titles() -> dict[str, str]:
    titles: dict[str, str] = {}
    with STATS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            titles[row["lien"].rstrip("/")] = row["titre"]
    return titles


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def analyse() -> list[dict]:
    titles, rows = published_titles(), []
    for note in sorted(NOTES.glob("*/*.md")):
        text = note.read_text(encoding="utf-8")
        props = proposals(text)
        published = next((titles[l.rstrip("/")] for l in LINK.findall(text) if l.rstrip("/") in titles), None)
        if not props or not published:
            continue
        # the readings keep only the start of the caption: compare it with the same length of each proposal
        scored = sorted(((similarity(p["texte"][: len(published)], published), p) for p in props), key=lambda x: -x[0])
        best_ratio, best = scored[0]
        rows.append({"reel": note.stem.replace(" - IA", ""), "publie": published, "ratio": round(best_ratio, 2),
                     "proposition": best["num"] if best_ratio >= USED else None, "preselection": best["pre"] and best_ratio >= USED,
                     "telle_quelle": best_ratio >= AS_IS, "propose": best["texte"][: len(published)],
                     "genre": best["genre"], "genre_pre": next((p["genre"] for p in props if p["pre"]), "")})
    return rows


def hypotheses(rows: list[dict]) -> list[str]:
    rewrites = [r for r in rows if not r["telle_quelle"]]
    counts = {name: sum(1 for r in rewrites if test(r["propose"], r["publie"])) for name, test in FEATURES.items()}
    return [f"{name} : {n} réécriture(s) sur {len(rewrites)}" for name, n in sorted(counts.items(), key=lambda x: -x[1])
            if n >= MIN_CASES]


FEELING = re.compile(r"ressenti|première personne", re.I)
FACT = re.compile(r"\d{1,2}(er)? (janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)|\d{4}|"
                  r"Wave-\d|Liens_\d|archives|daily vlog|filmé", re.I)


def preference(rows: list[dict]) -> list[str]:
    """Which preselections the creator sets aside, and what the creator takes instead (only when it repeats)."""
    set_aside = [r for r in rows if r["proposition"] and not r["preselection"]]
    feeling = sum(1 for r in set_aside if FEELING.search(r["genre_pre"]))
    fact = sum(1 for r in set_aside if FACT.search(r["publie"]))
    out = []
    if feeling >= MIN_CASES:
        out.append(f"présélection « ressenti à la première personne » écartée : {feeling} fois sur {len(set_aside)} présélections écartées")
    if fact >= MIN_CASES:
        out.append(f"à la place, une description qui donne le fait (œuvre, étape, date, contexte) : {fact} fois sur {len(set_aside)}")
    return out


def report(rows: list[dict]) -> list[str]:
    used = [r for r in rows if r["proposition"]]
    lines = [f"# Descriptions proposées et publiées ({len(rows)} Reels comparés)", "",
             f"- Une proposition publiée (même en partie) : {len(used)} sur {len(rows)}",
             f"- La présélection publiée : {sum(r['preselection'] for r in rows)} sur {len(rows)}",
             f"- Publiée telle quelle (première ligne) : {sum(r['telle_quelle'] for r in rows)} sur {len(rows)}", "",
             "| Reel | Choisie | Genre de la choisie | Présélection (genre) | Telle quelle | Publié (1re ligne) |",
             "| --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        pre = "oui" if r["preselection"] else f"non ({r['genre_pre']})"
        lines.append(f"| {r['reel'].replace('Reel ', '')} | {r['proposition'] or 'réécrite'} | {r['genre']} | {pre} | "
                     f"{'oui' if r['telle_quelle'] else 'non'} | {r['publie'][:70]} |")
    found = preference(rows) + hypotheses(rows)
    lines += ["", "## Hypothèses (traits revenus dans au moins deux réécritures ; à valider par le créateur)", ""]
    lines += [f"- {h}" for h in found] or ["- aucune encore"]
    return lines


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    lines = report(analyse())
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for line in lines:
        logger.info(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
