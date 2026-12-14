#!/usr/bin/env python3
"""What is already made: every montage of the system and every published Reel, to compare a pépite with (14 Dec. 2026).

The creator, 14 December 2026: before proposing a moment for views, « prendre en compte tout ce que j'ai déjà monté », so
the system does not cut, at random, rushes that add nothing. The shot level is handled by the catalogue (a shot already
in a plan is never proposed, its rush is flagged); this module works at the subject level, in words:
  - each montage of edits/ (not the vertical or cover variants): words of its name, the « Angle » of its BRIEF.md, the
    `reel` of its REVIEW.md and the notes of its shots, with its status and the views of its Reels (review/etages.json);
  - each Reel of the account (review/reels-api-stats.csv, last reading): the first line of its caption and its views,
    The creator's own « ARCHIVE » Reels included.
A pépite is compared to all of them by TF-IDF cosine on accent-free word stems. Read by reserve_vues.py (a close
subject is flagged, a very close one ranks after the others) and by menu_semaine.py (shown with the views it made).

    python3 -I tools/couverture.py "il soulève la plaque de mycélium"   # closest montages and Reels
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from catalogue import STOP, norm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EDITS = ROOT / "edits"
ETAGES = ROOT / "review" / "etages.json"
STATS = ROOT / "review" / "reels-api-stats.csv"
VARIANTS = re.compile(r"-(vertical|couverture|couv|cover)\b")
STEM = 6                 # words cut to their first letters: plaques -> plaque, matérialiser -> materi
MIN_WORD = 4
MIN_SHARED = 2           # one shared word is not a subject (« intéressant » matched « Intéressé ? DM »)
EXTRA_STOP = set("avec dans pour plus tres fait etre avoir cette tout tous elle mais donc alors comme encore juste "
                 "vraiment quand aussi parce voila sont etait vers chez fois bien meme leur leurs nous vous".split())


def words(text: str) -> list[str]:
    tokens = re.findall(r"[a-z]+", norm(text))
    return [t[:STEM] for t in tokens if len(t) >= MIN_WORD and t not in STOP and t not in EXTRA_STOP]


def section(text: str, title: str) -> str:
    m = re.search(rf"^## {title}\s*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return "" if not m or "À REMPLIR" in m.group(1) else m.group(1)


def views_by_montage() -> dict[str, float]:
    if not ETAGES.exists():
        return {}
    out: dict[str, float] = {}
    for r in json.loads(ETAGES.read_text(encoding="utf-8"))["reels"]:
        if r.get("montage") and r.get("vues"):
            out[r["montage"]] = max(out.get(r["montage"], 0), r["vues"])
    return out


def montage_docs() -> list[dict]:
    views, docs = views_by_montage(), []
    for folder in sorted(p for p in EDITS.iterdir() if p.is_dir() and not p.name.startswith("_")):
        if VARIANTS.search(folder.name):
            continue
        brief, review, plan = (folder / n for n in ("BRIEF.md", "REVIEW.md", "plan.json"))
        parts = [folder.name[11:].replace("-", " ")]
        parts.append(section(brief.read_text(encoding="utf-8"), "Angle") if brief.exists() else "")
        meta = review.read_text(encoding="utf-8")[:600] if review.exists() else ""
        status = re.search(r"^statut:\s*(.+)$", meta, re.MULTILINE)
        reel = re.search(r"^reel:\s*(.+)$", meta, re.MULTILINE)
        parts.append(reel.group(1) if reel else "")
        if plan.exists():
            parts += [s.get("note", "") for s in json.loads(plan.read_text(encoding="utf-8")).get("shots", [])]
        docs.append({"nom": folder.name, "type": "montage", "statut": status.group(1).strip() if status else "brief",
                     "vues": views.get(folder.name), "texte": " ".join(parts)})
    return docs


def reel_docs() -> list[dict]:
    if not STATS.exists():
        return []
    with STATS.open(encoding="utf-8") as handle:
        last = {r["media_id"]: r for r in csv.DictReader(handle)}
    return [{"nom": r["titre"], "type": "reel", "statut": f"publié le {r['publie_le']}", "lien": r["lien"],
             "vues": float(r["vues"]) if r["vues"] else None, "texte": r["titre"]} for r in last.values() if r["titre"]]


class Coverage:
    """TF-IDF index of what is already made; `closest` gives the nearest documents to a text."""

    def __init__(self, docs: list[dict] | None = None) -> None:
        self.docs = docs if docs is not None else montage_docs() + reel_docs()
        bags = [Counter(words(d["texte"])) for d in self.docs]
        df = Counter(w for bag in bags for w in bag)
        self.idf = {w: math.log((1 + len(bags)) / (1 + n)) + 1 for w, n in df.items()}
        self.vectors = [self.vector(bag) for bag in bags]

    def vector(self, bag: Counter) -> dict[str, float]:
        vec = {w: n * self.idf.get(w, 0.0) for w, n in bag.items() if w in self.idf}
        size = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {w: v / size for w, v in vec.items()}

    def closest(self, text: str, count: int = 3) -> list[tuple[float, dict]]:
        query = self.vector(Counter(words(text)))
        scored = [(sum(v * doc.get(w, 0.0) for w, v in query.items()), d) for doc, d in zip(self.vectors, self.docs)
                  if len(query.keys() & doc.keys()) >= MIN_SHARED]
        return sorted((s for s in scored if s[0] > 0), key=lambda s: -s[0])[:count]


def describe(score: float, doc: dict) -> str:
    seen = f", {int(doc['vues'])} vues" if doc.get("vues") else ""
    name = doc["nom"][11:] if doc["type"] == "montage" else f"« {doc['nom']} »"
    return f"{name} ({doc['type']} {doc['statut']}{seen}, proximité {score:.2f})"


if __name__ == "__main__":
    index = Coverage()
    for score, doc in index.closest(" ".join(sys.argv[1:]), 5):
        print(describe(score, doc))
