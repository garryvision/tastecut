#!/usr/bin/env python3
"""Catalogue of the rushes: every moment in text, labelled with a controlled vocabulary and linked (13 December 2026).

Prototype of the vault note « Cartographie des rushs pour des Reels d'essai - recherche du 13 décembre » and of the
« banque de plans » of the roadmap (phase 3): an index, not folders. Sources, all already on the Mac:
  - the shot log of a day (tools/shot_log.py), the first found of SHOTLOGS: Qwen4 with the Whisper transcript, chosen by
    the bench of 14 December 2026 (as good as Qwen3.8-Omni-Flash, a third of the price), else Qwen3.8-Omni-Flash;
    timed moments with action, words, subject, sharpness, 9:16, interest, hook, formats;
  - the vocabulary tools/templates/vocabulaire.json: concepts (facet, label, synonyms, broader concept);
  - the links: shots already used by a montage (edits/<day>-*/plan.json) and the views of its Reels (review/etages.json).
Each moment gets labels (its words matched to the vocabulary, its shot-log fields, the broader concepts, the openings it
could make, with the codes of etages.py). Search is by words (SQLite FTS5, BM25), with or without the vocabulary.
The database is derived and rebuilt from these files: derush/catalogue.sqlite (not in Git).

    python3 -I tools/catalogue.py construire 2026-04-27 [2026-10-27 ...]
    python3 -I tools/catalogue.py cherche "le scotch part sur le dégradé" [--jour 2026-04-27] [-n 10] [--brut]
    python3 -I tools/catalogue.py carte 2026-04-27        # what the day holds, by facet, and its best openings
    python3 -I tools/catalogue.py fiche 2026-04-27 0014   # a rush: moments, labels, montages and views
    python3 -I tools/catalogue.py eval 2026-04-27 [-n 10] # validated shots found by their note, raw and with vocabulary
    python3 -I tools/catalogue.py eval 2026-04-27 --journal shotlog-qwen-qwen4-35b-a3b-transcription.json
                                                          # model bench: that shot log alone, in its own database
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from rush_search import HIT_TOLERANCE_S, SELECT, validated_shots  # noqa: E402

logger = logging.getLogger("catalogue")

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "derush" / "catalogue.sqlite"
VOCABULARY = ROOT / "tools" / "templates" / "vocabulaire.json"
SHOTLOGS = ("shotlog-qwen-qwen4-35b-a3b-transcription.json", "shotlog-qwen-qwen3.8-omni-flash.json")
SHOTLOG: str | None = None   # eval --journal: this shot log only
ETAGES = ROOT / "review" / "etages.json"
STOP = set("les des une dans avec pour par puis qui que sur son ses sa leur est sont pas plus tres vers entre cette "
           "ces lui tout fait faire etre ont dont mais donc comme elle il on au aux du de la le un et en se ne "
           "plan geste moment clement artiste".split())
FIELD_CONCEPTS = {("sujet", "mains"): "mains", ("sujet", "visage"): "face-camera", ("sujet", "ecran"): "ecran",
                  ("sujet", "lieu"): "atelier", ("format", "revelation"): "oeuvre-finie", ("format", "vlog"): "vlog",
                  ("format", "ecran"): "ecran"}
GESTURES_MIN_HOOK = 2
TOP_MOMENTS = 300   # moments read to rank the rushes
LABEL_WEIGHT = 0.3  # weight of the labels column against the words of the moment (best of 0.1, 0.3, 0.7 on 27 April)
PREFIX_FROM = 4     # a query word longer than this also matches its longer forms (geste -> gestes)
OPENING = "ouverture"


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower().replace("’", "'"))
    return "".join(c for c in text if not unicodedata.combining(c))


def load_vocabulary() -> dict[str, dict]:
    concepts = json.loads(VOCABULARY.read_text(encoding="utf-8"))["concepts"]
    for cid, c in concepts.items():
        c["motifs"] = [re.compile(r"(?<![a-z])" + re.escape(norm(s))) for s in c["synonymes"] + [c["libelle"]]]
        c["mots"] = " ".join(sorted({norm(w) for s in c["synonymes"] + [c["libelle"], cid] for w in re.split(r"\W+", s) if len(w) > 2}))
    return concepts


def concepts_in(text: str, vocab: dict[str, dict]) -> set[str]:
    text = norm(text)
    return {cid for cid, c in vocab.items() if any(m.search(text) for m in c["motifs"])}


def labels_of(m: dict, vocab: dict[str, dict]) -> dict[str, str]:
    """Concept -> origin: words of the moment, its shot-log fields, broader concepts, then openings it could make."""
    found = {cid: "texte" for cid in concepts_in(f"{m['action']} {m['speech']} {m['why']}", vocab)}
    keys = [("sujet", m.get("subject"))] + [("format", f) for f in m.get("formats") or []]
    found.update({FIELD_CONCEPTS[k]: "champ" for k in keys if k in FIELD_CONCEPTS})
    if m.get("interest", 2) <= 1:
        found["temps-mort"] = "champ"
    for cid in list(found):
        broader = vocab[cid].get("plus_large")
        if broader and broader not in found:
            found[broader] = "plus-large"
    found.update({code: OPENING for code in openings(m, found, vocab)})
    return found


def openings(m: dict, found: dict, vocab: dict[str, dict]) -> set[str]:
    """Opening codes of etages.py this moment could make; a hint for proposing trial Reels, never a choice."""
    hook, codes = m.get("hook", 0), set()
    if "temps-mort" in found:
        return codes
    if hook >= GESTURES_MIN_HOOK and any(vocab[c]["facette"] == "geste" for c in found if c in vocab):
        codes.add("geste-en-cours")
    if "oeuvre-finie" in found:
        codes.add("resultat-d-abord")
    if m.get("speech") and hook >= GESTURES_MIN_HOOK:
        codes.add("visage-parle" if "face-camera" in found else "phrase-forte")
    if "question-ouverte" in found and hook >= GESTURES_MIN_HOOK:
        codes.add("question")
    if "ambiance" in found or ("plan-fixe" in found and not m.get("speech") and hook <= 1):
        codes.add("contemplation")
    return codes


def create(db: sqlite3.Connection) -> None:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS moments(id INTEGER PRIMARY KEY, jour, rush, debut REAL, fin REAL, action, parole, sujet,
        nettete, vertical, interet INTEGER, hook INTEGER, formats, pourquoi, source);
    CREATE TABLE IF NOT EXISTS concepts(id PRIMARY KEY, facette, libelle, plus_large);
    CREATE TABLE IF NOT EXISTS etiquettes(moment INTEGER, concept, origine);
    CREATE TABLE IF NOT EXISTS utilisations(jour, rush, debut REAL, fin REAL, montage, plan);
    CREATE TABLE IF NOT EXISTS reels(montage, id, vues REAL, saut REAL, etage, ouverture);
    CREATE VIRTUAL TABLE IF NOT EXISTS recherche USING fts5(texte, etiquettes, tokenize="unicode61 remove_diacritics 2");
    """)


def build_day(db: sqlite3.Connection, day: str, vocab: dict[str, dict]) -> int:
    folder = ROOT / "derush" / day
    path = folder / SHOTLOG if SHOTLOG else next((folder / n for n in SHOTLOGS if (folder / n).exists()), None)
    if not path or not path.exists():
        raise SystemExit(f"{day} : pas de journal de plans (tools/shot_log.py)")
    log = json.loads(path.read_text(encoding="utf-8"))
    for (mid,) in db.execute("SELECT id FROM moments WHERE jour=?", (day,)).fetchall():
        db.execute("DELETE FROM etiquettes WHERE moment=?", (mid,))
        db.execute("DELETE FROM recherche WHERE rowid=?", (mid,))
    db.execute("DELETE FROM moments WHERE jour=?", (day,))
    for m in log["moments"]:
        m.setdefault("speech", ""), m.setdefault("why", ""), m.setdefault("action", "")
        cur = db.execute("INSERT INTO moments(jour,rush,debut,fin,action,parole,sujet,nettete,vertical,interet,hook,formats,"
                         "pourquoi,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (day, m["rush"], m["start"], m["end"], m["action"], m["speech"], m.get("subject"), m.get("sharpness"),
                          int(bool(m.get("vertical_ok"))), m.get("interest"), m.get("hook"), ",".join(m.get("formats") or []),
                          m["why"], log.get("model", "")))
        labels = labels_of(m, vocab)
        db.executemany("INSERT INTO etiquettes VALUES(?,?,?)", [(cur.lastrowid, c, o) for c, o in labels.items()])
        words = " ".join(vocab[c]["mots"] if c in vocab else c for c in labels)
        db.execute("INSERT INTO recherche(rowid,texte,etiquettes) VALUES(?,?,?)",
                   (cur.lastrowid, f"{m['action']} {m['speech']} {m['why']}", words))
    return len(log["moments"])


def build_links(db: sqlite3.Connection, days: list[str]) -> None:
    for day in days:
        db.execute("DELETE FROM utilisations WHERE jour=?", (day,))
        for plan_path in sorted((ROOT / "edits").glob(f"{day}-*/plan.json")):
            for shot in json.loads(plan_path.read_text(encoding="utf-8")).get("shots", []):
                m = SELECT.match(Path(shot.get("src", "")).name)
                if m and "dur" in shot:
                    start = float(m.group(2)) + shot.get("in", 0)
                    db.execute("INSERT INTO utilisations VALUES(?,?,?,?,?,?)", (day, m.group(1), start,
                               start + shot["dur"] * shot.get("rate", 1), plan_path.parent.name, shot.get("id", "")))
    db.execute("DELETE FROM reels")
    if ETAGES.exists():
        db.executemany("INSERT INTO reels VALUES(?,?,?,?,?,?)", [(r.get("montage"), r["id"], r.get("vues"), r.get("saut"),
                       r.get("etage"), r.get("ouverture")) for r in json.loads(ETAGES.read_text(encoding="utf-8"))["reels"]])


def build(days: list[str]) -> None:
    vocab = load_vocabulary()
    DB.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB) as db:
        create(db)
        db.execute("DELETE FROM concepts")
        db.executemany("INSERT INTO concepts VALUES(?,?,?,?)", [(cid, c["facette"], c["libelle"], c.get("plus_large"))
                                                                 for cid, c in vocab.items()])
        for day in days:
            logger.info(f"{day} : {build_day(db, day, vocab)} moments")
        build_links(db, days)


def fts_query(text: str, raw: bool) -> str:
    """Words of the query, OR-ed, long ones as prefixes. Not widened to synonyms: on 27 April that lowered recall
    (rush in the first 10: 88 % against 90 %); the labels help from the index side, with a low weight (LABEL_WEIGHT)."""
    words = {w for w in re.findall(r"[a-z0-9-]+", norm(text)) if len(w) > 2 and w not in STOP}
    terms = [f'"{w}"*' if len(w) > PREFIX_FROM else f'"{w}"' for w in sorted(words)]
    return f"{'texte : ' if raw else ''}({' OR '.join(terms)})" if terms else ""


def search(text: str, day: str | None, depth: int, raw: bool = False) -> list[dict]:
    query = fts_query(text, raw)
    if not query:
        return []
    sql = ("SELECT m.id, m.jour, m.rush, m.debut, m.fin, m.action, m.parole FROM recherche r JOIN moments m ON m.id=r.rowid "
           "WHERE recherche MATCH ? " + ("AND m.jour=? " if day else "") + f"ORDER BY bm25(recherche, 1.0, {LABEL_WEIGHT}) LIMIT ?")
    with sqlite3.connect(DB) as db:
        rows = db.execute(sql, (query, day, depth) if day else (query, depth)).fetchall()
    return [dict(zip(("id", "jour", "rush", "debut", "fin", "action", "parole"), r)) for r in rows]


def used_in(db: sqlite3.Connection, day: str, rush: str, start: float, end: float) -> list[str]:
    rows = db.execute("SELECT DISTINCT u.montage, MAX(r.vues) FROM utilisations u LEFT JOIN reels r ON r.montage=u.montage "
                      "WHERE u.jour=? AND u.rush=? AND u.debut<? AND u.fin>? GROUP BY u.montage", (day, rush, end, start))
    return [f"{mo[11:]}" + (f" ({int(v)} vues)" if v else "") for mo, v in rows]


def clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"


def show_search(text: str, day: str | None, depth: int, raw: bool) -> None:
    with sqlite3.connect(DB) as db:
        for m in search(text, day, depth, raw):
            tags = [c for (c,) in db.execute("SELECT concept FROM etiquettes WHERE moment=?", (m["id"],))]
            used = used_in(db, m["jour"], m["rush"], m["debut"], m["fin"])
            logger.info(f"{m['jour']} {m['rush']} {clock(m['debut'])}-{clock(m['fin'])}  {m['action'][:90]}\n"
                        f"      {', '.join(tags)}" + (f"\n      déjà dans : {', '.join(used)}" if used else ""))


def day_map(day: str) -> None:
    with sqlite3.connect(DB) as db:
        total, = db.execute("SELECT COUNT(*) FROM moments WHERE jour=?", (day,)).fetchone()
        logger.info(f"{day} : {total} moments")
        rows = db.execute("SELECT COALESCE(c.facette, e.origine), e.concept, COUNT(*) FROM etiquettes e JOIN moments m ON m.id=e.moment "
                          "LEFT JOIN concepts c ON c.id=e.concept WHERE m.jour=? GROUP BY 1, 2 ORDER BY 1, 3 DESC", (day,)).fetchall()
        for facet in dict.fromkeys(r[0] for r in rows):
            logger.info(f"  {facet:10} " + ", ".join(f"{c} {n}" for f, c, n in rows if f == facet))
        logger.info("Meilleures ouvertures possibles (hook, puis intérêt) :")
        for (code,) in db.execute("SELECT DISTINCT e.concept FROM etiquettes e JOIN moments m ON m.id=e.moment "
                                  "WHERE m.jour=? AND e.origine=?", (day, OPENING)).fetchall():
            best = db.execute("SELECT m.rush, m.debut, m.fin, m.action FROM etiquettes e JOIN moments m ON m.id=e.moment "
                              "WHERE m.jour=? AND e.concept=? ORDER BY m.hook DESC, m.interet DESC LIMIT 3", (day, code)).fetchall()
            logger.info(f"  {code}\n" + "\n".join(f"      {r} {clock(a)}-{clock(b)} {t[:80]}" for r, a, b, t in best))


def rush_sheet(day: str, rush: str) -> None:
    with sqlite3.connect(DB) as db:
        for mid, start, end, action, words, hook in db.execute(
                "SELECT id, debut, fin, action, parole, hook FROM moments WHERE jour=? AND rush=? ORDER BY debut", (day, rush)):
            tags = [c for (c,) in db.execute("SELECT concept FROM etiquettes WHERE moment=?", (mid,))]
            used = used_in(db, day, rush, start, end)
            logger.info(f"{clock(start)}-{clock(end)} h{hook} {action[:90]}" + (f" « {words[:60]} »" if words else "")
                        + f"\n      {', '.join(tags)}" + (f"\n      déjà dans : {', '.join(used)}" if used else ""))


def evaluate(day: str, depth: int) -> None:
    shots = validated_shots(day)
    for raw in (True, False):
        moment_hits, rush_hits = [], []
        for shot in shots:
            found = search(shot["requete"], day, TOP_MOMENTS, raw)
            moment_hits.append(next((i + 1 for i, m in enumerate(found[:depth]) if m["rush"] == shot["rush"]
                                     and m["debut"] - HIT_TOLERANCE_S <= shot["fin"] and m["fin"] + HIT_TOLERANCE_S >= shot["debut"]), None))
            rushes = list(dict.fromkeys(m["rush"] for m in found))
            rush_hits.append(rushes.index(shot["rush"]) + 1 if shot["rush"] in rushes else None)
        name = "brut (mots du journal)" if raw else "avec étiquettes"
        for label, hits in (("bon moment", moment_hits), ("bon rush", rush_hits)):
            shares = [sum(1 for h in hits if h and h <= k) / len(hits) for k in (1, 5, depth)]
            logger.info(f"{name:24} {label:11} 1er {shares[0]:.0%}  5 premiers {shares[1]:.0%}  {depth} premiers {shares[2]:.0%}")
    logger.info(f"({len(shots)} plans de montages validés, requête = leur note)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("construire").add_argument("jours", nargs="+")
    find = sub.add_parser("cherche")
    find.add_argument("texte")
    find.add_argument("--jour")
    find.add_argument("-n", type=int, default=10)
    find.add_argument("--brut", action="store_true", help="sans le vocabulaire")
    sub.add_parser("carte").add_argument("jour")
    sheet = sub.add_parser("fiche")
    sheet.add_argument("jour")
    sheet.add_argument("rush")
    ev = sub.add_parser("eval")
    ev.add_argument("jour")
    ev.add_argument("-n", type=int, default=10)
    ev.add_argument("--journal", help="un autre journal de plans de la journée (banc d'essai des modèles)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if getattr(args, "journal", None):
        global SHOTLOG, DB
        SHOTLOG, DB = args.journal, DB.with_name(f"catalogue-banc-{Path(args.journal).stem}.sqlite")
        DB.unlink(missing_ok=True)
        build([args.jour])
    if args.action == "construire":
        build(args.jours)
    elif args.action == "cherche":
        show_search(args.texte, args.jour, args.n, args.brut)
    elif args.action == "carte":
        day_map(args.jour)
    elif args.action == "fiche":
        rush_sheet(args.jour, args.rush)
    else:
        evaluate(args.jour, args.n)


if __name__ == "__main__":
    main()
