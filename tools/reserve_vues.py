#!/usr/bin/env python3
"""Réserve à vues : the best moments of every derushed day, ready for a « découverte » preset (14 December 2026).

The creator, 14 December 2026: the montages meant for views do not depend on the date of the rushes, so they are drawn from
one pool across all days instead of day by day; « on garde seulement les meilleurs moments ». Built from the rush
catalogue (derush/catalogue.sqlite, tools/catalogue.py), never from a new analysis:
  - kept: a moment with hook and interest both at least MIN_SCORE, vertical crop possible, sharp (a moving camera is
    accepted for escalade-chute); neighbouring kept moments of one rush are merged into one « pépite »;
  - left out: a moment already used by a montage (edits/*/plan.json), a range of tools/templates/reserve_exclusions.json
    (t-shirt launch), a pépite the creator marked « ecarte »;
  - flagged: a day the creator already published themselves as « ARCHIVE <date> » (journee_usages.py), to look at first;
  - preset: a first guess from the shot-log words (PRESET_RULES), always to check on the images before proposing it.
Writes review/reserve-vues.md (by preset, best first, one frame per pépite in review/reserve-vues/) and
review/reserve-vues.json. The creator's choices live in review/reserve-vues-etat.json and survive every rebuild.
The night factory rebuilds it after each night (usine_nuit.py); the weekly montage session starts from it.

    python3 -I tools/reserve_vues.py construire [--images]   # catalogue days with a shot log, then the pool
    python3 -I tools/reserve_vues.py liste [--preset revelation] [--jour 2026-10-27] [-n 20]
    python3 -I tools/reserve_vues.py marquer 2026-10-27_0012_192 retenu|ecarte|monte [--note "..."]
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from catalogue import DB, SHOTLOGS, build  # noqa: E402
from couverture import Coverage, describe  # noqa: E402
from journee_usages import archives_by_day  # noqa: E402

logger = logging.getLogger("reserve_vues")

ROOT = Path(__file__).resolve().parent.parent
EXCLUSIONS = ROOT / "tools" / "templates" / "reserve_exclusions.json"
OUT_MD = ROOT / "review" / "reserve-vues.md"
OUT_JSON = ROOT / "review" / "reserve-vues.json"
STATE = ROOT / "review" / "reserve-vues-etat.json"
FRAMES = ROOT / "review" / "reserve-vues"
STATUSES = ("retenu", "ecarte", "monte")
MIN_SCORE = 4          # hook and interest (shot log, 0 to 5) both at least this
MERGE_GAP_S = 1.0      # two kept moments of one rush closer than this make one pépite
MAX_PEPITE_S = 60.0    # a longer run is cut: a découverte Reel lasts 6 to 35 s
PER_RUSH = 2           # best pépites kept per rush, so one long take does not fill the list
SHOWN_PER_PRESET = 15  # lines per preset in the markdown
SPEECH_CHARS = 140
FRAME_HEIGHT = 320
PRESET_RULES = [  # (preset, required format or None, words, required subjects or None); the first match wins
    ("erreur-rattrapage", None, r"\brat[ée]|accident|\btomb[ée]|cass[ée]|bavure|\boups|erreur|\br[ée]par|rattrap", None),
    ("escalade-chute", None, r"explos(?:e|é|ion)|d[ée]g[ée]n[èe]r|\bchute|fou rire|renvers|s'effondr", None),
    ("revelation", "revelation", None, None),
    ("revelation", None, r"r[ée]v[èe]l|d[ée]coll|arrach|d[ée]voil", None),
    ("parole-forte", "parole", None, {"visage"}),
    ("observation-matiere", "geste", None, {"mains", "oeuvre"}),
]
SILENT_PRESETS = {"observation-matiere"}  # a pépite of these has no speech
SHAKY_OK = {"escalade-chute"}
CLOSE_SHOWN = 0.28       # subject proximity (couverture.py) shown from here: about 3 in 4 right at 0.30 (14 Dec. 2026)
CLOSE_TAKEN = 0.36       # from here the subject counts as already made: the pépite ranks after the others


def text_of(m: dict) -> str:
    return f"{m['action']} {m['parole']} {m['pourquoi']}".lower()


def guess_preset(m: dict) -> str | None:
    formats = set((m["formats"] or "").split(","))
    for preset, fmt, words, subjects in PRESET_RULES:
        if fmt and fmt not in formats or words and not re.search(words, text_of(m)):
            continue
        if subjects and m["sujet"] not in subjects or preset in SILENT_PRESETS and m["parole"]:
            continue
        return preset
    return None


def excluded_rushes(db: sqlite3.Connection, rules: dict) -> set[tuple[str, str]]:
    """A whole rush is left out when one of its moments, strong or not, holds an excluded word (a t-shirt session)."""
    rows = db.execute("SELECT jour, rush, action, parole, pourquoi FROM moments").fetchall()
    return {(r[0], r[1]) for r in rows if any(re.search(w["motif"], f"{r[2]} {r[3]} {r[4]}".lower())
                                              for w in rules.get("mots_exclus", []))}


def excluded(m: dict, rules: dict, rushes: set[tuple[str, str]]) -> bool:
    in_range = any(r["jour"] == m["jour"] and r["rushs"][0] <= m["rush"] <= r["rushs"][1] for r in rules["plages"])
    whole_day = any(d["jour"] == m["jour"] for d in rules.get("jours", []))
    return in_range or whole_day or (m["jour"], m["rush"]) in rushes


def signals(m: dict, rules: dict) -> list[str]:
    return [w["raison"] for w in rules.get("mots_signales", []) if re.search(w["motif"], text_of(m))]


def strong_moments(db: sqlite3.Connection, rules: dict) -> list[dict]:
    rushes = excluded_rushes(db, rules)
    db.row_factory = sqlite3.Row
    rows = db.execute("SELECT * FROM moments WHERE hook>=? AND interet>=? AND vertical=1 ORDER BY jour, rush, debut",
                      (MIN_SCORE, MIN_SCORE)).fetchall()
    kept = []
    for row in rows:
        m = dict(row)
        m["preset"] = guess_preset(m)
        if not m["preset"] or excluded(m, rules, rushes):
            continue
        m["signal"] = signals(m, rules)
        if m["nettete"] != "nette" and not (m["nettete"] == "bouge" and m["preset"] in SHAKY_OK):
            continue
        used = db.execute("SELECT 1 FROM utilisations WHERE jour=? AND rush=? AND debut<? AND fin>? LIMIT 1",
                          (m["jour"], m["rush"], m["fin"], m["debut"])).fetchone()
        if not used:
            kept.append(m)
    return kept


def merge(moments: list[dict]) -> list[dict]:
    """Neighbouring moments of one rush become one pépite: best scores, first strong preset, words joined."""
    pepites: list[dict] = []
    for m in moments:
        last = pepites[-1] if pepites else None
        if (last and last["jour"] == m["jour"] and last["rush"] == m["rush"] and m["debut"] - last["fin"] <= MERGE_GAP_S
                and m["fin"] - last["debut"] <= MAX_PEPITE_S):
            last["fin"] = m["fin"]
            last["hook"], last["interet"] = max(last["hook"], m["hook"]), max(last["interet"], m["interet"])
            last["action"] += f" / {m['action']}"
            last["parole"] = f"{last['parole']} {m['parole']}".strip()
            last["signal"] = sorted(set(last["signal"]) | set(m["signal"]))
            continue
        pepites.append({k: m[k] for k in ("jour", "rush", "debut", "fin", "hook", "interet", "action", "parole",
                                          "pourquoi", "preset", "nettete", "signal")})
    for p in pepites:
        p["id"] = re.sub(r"[^\w-]+", "-", f"{p['jour']}_{p['rush']}_{int(p['debut'])}")
        p["score"] = 2 * p["hook"] + p["interet"]
    return pepites


def best_per_rush(pepites: list[dict]) -> list[dict]:
    pepites = sorted(pepites, key=lambda p: (-p["score"], p["debut"] - p["fin"]))
    count: dict[tuple, int] = {}
    out = []
    for p in pepites:
        key = (p["jour"], p["rush"])
        count[key] = count.get(key, 0) + 1
        if count[key] <= PER_RUSH:
            out.append(p)
    return out


def load_json(path: Path, default: dict) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def pool() -> list[dict]:
    rules = load_json(EXCLUSIONS, {"plages": []})
    with sqlite3.connect(DB) as db:
        pepites = best_per_rush(merge(strong_moments(db, rules)))
        for p in pepites:  # another part of the rush is already in a montage: the angle may be taken
            rows = db.execute("SELECT DISTINCT montage FROM utilisations WHERE jour=? AND rush=?", (p["jour"], p["rush"]))
            p["signal"] += [f"rush déjà monté : {m[11:]}" for (m,) in rows if not m.endswith("-vertical")]
    state = load_json(STATE, {})
    archives = archives_by_day()
    covered(pepites)
    for p in pepites:
        p["statut"] = state.get(p["id"], {}).get("statut", "candidat")
        p["note"] = state.get(p["id"], {}).get("note", "")
        p["archive"] = bool(archives.get(p["jour"]))
    return [p for p in pepites if p["statut"] != "ecarte"]


def covered(pepites: list[dict]) -> None:
    """The closest montage or Reel already made, in words (couverture.py); a very close one is a signal."""
    index = Coverage()
    for p in pepites:
        match = index.closest(f"{p['action']} {p['parole']} {p['pourquoi']}", 1)
        p["proche"] = describe(*match[0]) if match and match[0][0] >= CLOSE_SHOWN else ""
        if match and match[0][0] >= CLOSE_TAKEN:
            p["signal"].append(f"sujet déjà traité : {describe(*match[0])}")


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def frame(p: dict, folder: Path = FRAMES) -> Path | None:
    """One frame from the middle of the pépite, read from the day's 360p proxies (light, no queue needed).

    `folder` lets pont_structure.py write its own frames; the file name is the pépite's id, its slashes replaced."""
    target = folder / f"{p['id'].replace('/', '_')}.jpg"
    manifest = ROOT / "derush" / p["jour"] / "proxies.json"
    if target.exists() or not manifest.exists():
        return target if target.exists() else None
    t = (p["debut"] + p["fin"]) / 2
    chunk = next((c for c in json.loads(manifest.read_text(encoding="utf-8"))
                  if c["rush"] == p["rush"] and c["offset"] <= t < c["offset"] + c["duration"]), None)
    source = ROOT / "derush" / p["jour"] / "proxies" / chunk["chunk"] if chunk else None
    if not source or not source.exists():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(["nice", "-n", "15", "ffmpeg", "-v", "error", "-y", "-ss", f"{t - chunk['offset']:.1f}", "-i",
                    str(source), "-frames:v", "1", "-vf", f"scale=-2:{FRAME_HEIGHT}", str(target)], check=False)
    return target if target.exists() else None


def line(p: dict, image: Path | None) -> str:
    words = f" « {p['parole'][:SPEECH_CHARS]}{'…' if len(p['parole']) > SPEECH_CHARS else ''} »" if p["parole"] else ""
    flags = (" · ⚠ journée déjà publiée en archive" if p["archive"] else "") + "".join(
        f" · ⚠ {s}" for s in p["signal"]) + (
        f" · **{p['statut']}**" if p["statut"] != "candidat" else "") + (
        f" · proche : {p['proche']}" if p.get("proche") and p["proche"] not in " ".join(p["signal"]) else "") + (f" · {p['note']}" if p["note"] else "")
    shot = f"\n  ![]({image.relative_to(OUT_MD.parent)})" if image else ""
    return (f"- **{p['jour']} · {p['rush']} · {clock(p['debut'])}–{clock(p['fin'])}** (accroche {p['hook']}, intérêt "
            f"{p['interet']}) {p['action'][:200]}{words}{flags}  \n  `{p['id']}`{shot}")


def write(pepites: list[dict], images: bool) -> None:
    days = sorted({p["jour"] for p in pepites})
    by_preset: dict[str, list[dict]] = {}
    for p in pepites:
        by_preset.setdefault(p["preset"], []).append(p)
    lines = [f"# Réserve à vues — {date.today():%d/%m/%Y}", "",
             f"{len(pepites)} pépites, {len(days)} journées ({', '.join(days)}). Le preset est une première piste, "
             "à vérifier sur les images (règle des presets). Généré par `tools/reserve_vues.py` : ne pas modifier à la "
             "main, marquer avec `reserve_vues.py marquer <id> retenu|ecarte|monte`.", ""]
    for preset, items in sorted(by_preset.items(), key=lambda kv: -len(kv[1])):
        lines += [f"## {preset} ({len(items)})", ""]
        lines += [line(p, frame(p) if images else None) for p in items[:SHOWN_PER_PRESET]] + [""]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    ids = {p["id"] for p in pepites}
    for stale in FRAMES.glob("*.jpg") if FRAMES.exists() else []:
        if stale.stem not in ids:
            stale.unlink()
    OUT_JSON.write_text(json.dumps(pepites, ensure_ascii=False, indent=1), encoding="utf-8")
    logger.info(f"{len(pepites)} pépites sur {len(days)} journées → {OUT_MD.relative_to(ROOT)}")


def catalogued_days() -> list[str]:
    """Every derushed day with a shot log; the catalogue is rebuilt for all of them (local, a few seconds)."""
    return sorted(d.name for d in (ROOT / "derush").iterdir() if d.is_dir() and any((d / n).exists() for n in SHOTLOGS))


def mark(pid: str, status: str, note: str) -> None:
    state = load_json(STATE, {})
    state[pid] = {"statut": status, "note": note, "le": date.today().isoformat()}
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    logger.info(f"{pid} : {status}")


def show(preset: str | None, day: str | None, count: int) -> None:
    items = [p for p in load_json(OUT_JSON, []) if (not preset or p["preset"] == preset) and (not day or p["jour"] == day)]
    for p in items[:count]:
        logger.info(f"{p['id']:<24} {p['preset']:<20} {p['hook']}/{p['interet']}  {p['action'][:90]}")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["construire", "liste", "marquer"])
    parser.add_argument("id", nargs="?")
    parser.add_argument("statut", nargs="?", choices=STATUSES)
    parser.add_argument("--note", default="")
    parser.add_argument("--images", action="store_true")
    parser.add_argument("--preset")
    parser.add_argument("--jour")
    parser.add_argument("-n", type=int, default=20)
    args = parser.parse_args()
    if args.action == "construire":
        build(catalogued_days())
        write(pool(), args.images)
    elif args.action == "liste":
        show(args.preset, args.jour, args.n)
    elif not (args.id and args.statut):
        parser.error("marquer <id> retenu|ecarte|monte")
    else:
        mark(args.id, args.statut, args.note)


if __name__ == "__main__":
    main()
