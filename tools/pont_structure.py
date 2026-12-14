"""Pont structure → rushs: what, in the creator's own rushes, could remake the structure of a reference fiche (14 Dec. 2026).

Vault « Systèmes viraux et inspiration hors niche - recherche du 14 décembre », step 6. For one fiche of
review/structures/ (tools/fiche_reference.py), a text model on OpenRouter (key in the Keychain, as shot_log.py):
  - reads every candidate moment of the rush catalogue (derush/catalogue.sqlite: sharp, vertical crop possible,
    interest ≥ MIN_INTEREST, not excluded by reserve_exclusions.json, not already used by a montage) by batches of
    BATCH, and scores two roles against the fiche: `ouverture` (could be the first image) and `corps` (body material);
  - for a spoken structure, picks up to 12 of the phrases-accroches (review/phrases-accroches/jugees.jsonl,
    tools/phrases_accroche.py) as hook, thread or ending;
  - groups by day: a day holding both a chosen phrase and strong moments is a « unité » that can be cut from one
    session, which keeps the documentary truth (one day, one work).
Writes review/structures/<fiche id>-pont.md with one frame per opening candidate (360p proxies, as reserve_vues.py)
and a contact sheet review/structures/_planches/<fiche id>-pont.jpg to look at the openings in one go.
Every answer is cached per batch, model and prompt. The scores are a first sort: the candidates are checked on the
images, then in motion, before a brief names them; the creator decides.

    python3 -I tools/pont_structure.py review/structures/josielewisart-Df7ZbrTCFiw.md [--limite 2]
    python3 -I tools/pont_structure.py json     # read-only, for a dashboard: every <fiche>-pont.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sqlite3
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
import reserve_vues as rv
import shot_log

logger = logging.getLogger("pont_structure")

ROOT = Path(__file__).resolve().parent.parent
STRUCTURES = ROOT / "review" / "structures"
CACHE = STRUCTURES / "_cache-pont"
FRAMES = STRUCTURES / "_images-pont"
PHRASES = ROOT / "review" / "phrases-accroches" / "jugees.jsonl"
TEMPLATES = Path(__file__).resolve().parent / "templates"
MODEL = "google/gemini-3.8-flash"  # same choice as phrases_accroche.py (14 December 2026)
PROMPT_VERSION = "v1"
JSON_VERSION = 1  # bump when a field of the -pont.json changes: a dashboard reads it
MIN_INTEREST = 3
BATCH = 120
WORKERS = 4
MIN_ROLE = 4
SHOWN = 12
SHEET_COLUMNS = 6
TILE_W, TILE_H = 430, 240
PROPOSAL_SECTION = r"\n## Proposition du pont.*?(?=\n## |\Z)"  # written by hand after looking at the frames
SILENT_PRESETS = {"transformation-rapide", "observation-matiere", "revelation"}


def fiche_text(path: Path) -> tuple[dict, str]:
    """Front matter fields and the fiche without its quoted transcript (external content) nor our proposal."""
    text = path.read_text(encoding="utf-8")
    head, body = text.split("---", 2)[1:]
    fields = dict(line.split(": ", 1) for line in head.strip().splitlines() if ": " in line)
    body = re.sub(PROPOSAL_SECTION, "", body.split("> [!quote]")[0], flags=re.S)  # never send our own proposal: it biases
    return fields, body.strip()


def candidates(db: sqlite3.Connection) -> list[dict]:
    rules = rv.load_json(rv.EXCLUSIONS, {"plages": []})
    rushes = rv.excluded_rushes(db, rules)
    db.row_factory = sqlite3.Row
    rows = db.execute("SELECT * FROM moments WHERE interet>=? AND vertical=1 AND nettete='nette' "
                      "ORDER BY jour, rush, debut", (MIN_INTEREST,)).fetchall()
    kept = []
    for row in rows:
        m = dict(row)
        if rv.excluded(m, rules, rushes):
            continue
        if db.execute("SELECT 1 FROM utilisations WHERE jour=? AND rush=? AND debut<? AND fin>? LIMIT 1",
                      (m["jour"], m["rush"], m["fin"], m["debut"])).fetchone():
            continue
        m["id"] = f"{m['jour']}/{m['rush']}@{m['debut']:.1f}"
        kept.append(m)
    return kept


def ask(prompt: str, key: str) -> tuple[dict, float]:
    """One model call, cached on disk by model, prompt version and content."""
    digest = hashlib.sha256(f"{MODEL}|{PROMPT_VERSION}|{prompt}".encode()).hexdigest()[:20]
    cached = CACHE / f"{digest}.json"
    if cached.exists():
        return json.loads(cached.read_text(encoding="utf-8"))["reponse"], 0.0
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"}, "usage": {"include": True}}
    answer = shot_log.post(body, key)
    text = answer["choices"][0]["message"]["content"] or "{}"
    parsed = json.JSONDecoder().raw_decode(text[text.find("{"):])[0]
    cost = float(answer.get("usage", {}).get("cost") or 0.0)
    CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps({"reponse": parsed, "cout": cost}, ensure_ascii=False), encoding="utf-8")
    return parsed, cost


def moment_line(i: int, m: dict) -> str:
    speech = f" | parole : {m['parole'][:120]}" if m["parole"] else ""
    return f"{i}. {m['jour']} {m['rush']} {m['debut']:.0f}-{m['fin']:.0f} s | {m['action'][:220]}{speech} | {m['sujet']}"


def score_moments(fiche: str, moments: list[dict], key: str, limit: int | None) -> tuple[list[dict], float]:
    template = (TEMPLATES / "pont_structure_prompt.md").read_text(encoding="utf-8").replace("{fiche}", fiche)
    batches = [moments[i:i + BATCH] for i in range(0, len(moments), BATCH)][:limit]

    def run(batch: list[dict]) -> tuple[list[dict], float]:
        prompt = template + "\n\n" + "\n".join(moment_line(i, m) for i, m in enumerate(batch, 1))
        try:
            answer, cost = ask(prompt, key)
        except (RuntimeError, ValueError, KeyError) as e:
            logger.error(f"lot {batch[0]['id']} : {e}")
            return [], 0.0
        kept = []
        for item in answer.get("moments", []):
            index = int(item.get("id", 0))
            if 1 <= index <= len(batch) and max(int(item.get("ouverture", 0)), int(item.get("corps", 0))) >= MIN_ROLE:
                kept.append(batch[index - 1] | {"ouverture": int(item.get("ouverture", 0)),
                                                "corps": int(item.get("corps", 0)), "pourquoi": item.get("pourquoi", "")})
        return kept, cost

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(run, batches))
    logger.info(f"{len(batches)} lots de moments, coût {sum(c for _, c in results):.3f} $")
    return [m for kept, _ in results for m in kept], sum(c for _, c in results)


def pick_phrases(fiche: str, key: str) -> tuple[list[dict], float]:
    phrases = [json.loads(line) for line in PHRASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    template = (TEMPLATES / "pont_phrases_prompt.md").read_text(encoding="utf-8").replace("{fiche}", fiche)
    lines = [f"{i}. [{p['type']}] « {p['texte']} » (avant : {p['avant'][:80]})" for i, p in enumerate(phrases, 1)]
    answer, cost = ask(template + "\n\n" + "\n".join(lines), key)
    chosen = []
    for item in answer.get("phrases", []):
        index = int(item.get("id", 0))
        if 1 <= index <= len(phrases):
            chosen.append(phrases[index - 1] | {"role": item.get("role", ""), "score_pont": item.get("score", 0),
                                                "pourquoi_pont": item.get("pourquoi", "")})
    return chosen, cost


def units(phrases: list[dict], moments: list[dict]) -> list[tuple[str, list[dict], list[dict]]]:
    """Days holding both a chosen phrase and strong moments: one session that can carry the whole structure."""
    by_day = defaultdict(list)
    for m in moments:
        by_day[m["jour"]].append(m)
    days = {p["jour"] for p in phrases if by_day.get(p["jour"])}
    ranked = sorted(days, key=lambda d: -sum(m["ouverture"] + m["corps"] for m in by_day[d]))
    return [(d, [p for p in phrases if p["jour"] == d],
             sorted(by_day[d], key=lambda m: -(m["ouverture"] + m["corps"]))[:6]) for d in ranked]


def contact_sheet(images: list[Path], target: Path) -> None:
    """The opening candidates side by side, SHEET_COLUMNS per row, to look at them in one image."""
    if not images:
        return
    inputs = [arg for image in images for arg in ("-i", str(image))]
    tiles = "".join(f"[{i}:v]scale=-2:{TILE_H},pad={TILE_W}:{TILE_H}:(ow-iw)/2:0[v{i}];" for i in range(len(images)))
    layout = "|".join(f"{(i % SHEET_COLUMNS) * TILE_W}_{(i // SHEET_COLUMNS) * TILE_H}" for i in range(len(images)))
    stack = "".join(f"[v{i}]" for i in range(len(images)))
    graph = f"{tiles}{stack}xstack=inputs={len(images)}:layout={layout}:fill=black" if len(images) > 1 \
        else f"[0:v]scale=-2:{TILE_H}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-frames:v", "1", str(target)],
                   check=False, timeout=120)


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def moment_row(m: dict, image: Path | None) -> str:
    picture = f"![]({image.relative_to(STRUCTURES)})" if image else ""
    return (f"| {m['ouverture']} | {m['corps']} | `{m['id']}` ({clock(m['debut'])}-{clock(m['fin'])}) | "
            f"{m['action'][:160]} | {m['pourquoi']} | {picture} |")


def write_report(fid: str, fiche: dict, openings: list[dict], body: list[dict], phrases: list[dict],
                 unit_list: list, cost: float) -> Path:
    images = [rv.frame(m, FRAMES) for m in openings]
    contact_sheet([i for i in images if i], STRUCTURES / "_planches" / f"{fid}-pont.jpg")
    header = "| Ouv. | Corps | Moment | Action | Pourquoi | Image |\n| --- | --- | --- | --- | --- | --- |"
    out = [f"# Pont : {fid}", "",
           f"Ce que les rushs du créateur peuvent rejouer de la structure « {fiche.get('preset_compatible', '?')} » "
           f"de la fiche [{fid}]({fid}.md). Tri par Gemini ({cost:.2f} $), à vérifier sur les images puis en "
           "mouvement ; rien n'est choisi tant que le créateur ne l'a pas vu. Planche des ouvertures : "
           f"`_planches/{fid}-pont.jpg`.", "", "## Ouvertures candidates", "", header,
           *(moment_row(m, i) for m, i in zip(openings, images)), "", "## Matière pour le corps", "", header,
           *(moment_row(m, None) for m in body), ""]
    if phrases:
        out += ["## Phrases du créateur pour cette structure", "", "| Rôle | Score | Phrase | Où | Pourquoi |",
                "| --- | --- | --- | --- | --- |",
                *(f"| {p['role']} | {p['score_pont']} | « {p['texte']} » | `{p['id']}` | {p['pourquoi_pont']} |"
                  for p in phrases), "", "## Unités d'une même journée (phrase + plans)", ""]
        for day, day_phrases, day_moments in unit_list or [("aucune", [], [])]:
            out += [f"### {day}", "", *(f"- « {p['texte']} » (`{p['id']}`, {p['role']})" for p in day_phrases),
                    *(f"- `{m['id']}` ouv. {m['ouverture']}, corps {m['corps']} : {m['action'][:120]}"
                      for m in day_moments), ""]
    target = STRUCTURES / f"{fid}-pont.md"
    target.write_text("\n".join(out), encoding="utf-8")
    write_json(fid, fiche, openings, images, body, phrases, unit_list, cost)
    return target


MOMENT_FIELDS = ("id", "jour", "rush", "debut", "fin", "action", "parole", "ouverture", "corps", "pourquoi")
PHRASE_FIELDS = ("id", "jour", "rush", "debut", "fin", "texte", "type", "role", "score_pont", "pourquoi_pont")


def write_json(fid: str, fiche: dict, openings: list[dict], images: list, body: list[dict], phrases: list[dict],
               unit_list: list, cost: float) -> None:
    """review/structures/<fiche>-pont.json, read by a dashboard (read only; no decision is stored here)."""
    pick = lambda d, keys: {k: d.get(k) for k in keys}  # noqa: E731
    data = {"version": JSON_VERSION, "fiche": fid, "preset": fiche.get("preset_compatible"), "modele": MODEL,
            "cout": round(cost, 3),
            "ouvertures": [pick(m, MOMENT_FIELDS) | {"image": str(i.relative_to(ROOT)) if i else None}
                           for m, i in zip(openings, images)],
            "corps": [pick(m, MOMENT_FIELDS) for m in body], "phrases": [pick(p, PHRASE_FIELDS) for p in phrases],
            "unites": [{"jour": d, "phrases": [p["id"] for p in ps], "moments": [m["id"] for m in ms]}
                       for d, ps, ms in unit_list]}
    (STRUCTURES / f"{fid}-pont.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if len(sys.argv) > 1 and sys.argv[1] == "json":  # read-only, for a dashboard: every bridge already run
        print(json.dumps({"version": JSON_VERSION, "ponts": [json.loads(p.read_text(encoding="utf-8"))
                          for p in sorted(STRUCTURES.glob("*-pont.json"))]}, ensure_ascii=False, indent=1))
        return
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("fiche", type=Path)
    parser.add_argument("--limite", type=int, help="nombre de lots de moments au plus (essai)")
    args = parser.parse_args()
    fields, fiche = fiche_text(args.fiche)
    with sqlite3.connect(rv.DB) as db:
        moments = candidates(db)
    logger.info(f"{len(moments)} moments candidats")
    key = shot_log.read_key()
    scored, cost = score_moments(fiche, moments, key, args.limite)
    phrases, phrase_cost = ([], 0.0) if fields.get("preset_compatible") in SILENT_PRESETS else pick_phrases(fiche, key)
    openings = sorted((m for m in scored if m["ouverture"] >= MIN_ROLE), key=lambda m: (-m["ouverture"], -m["corps"]))
    seen, unique = set(), []
    for m in openings:  # one opening per rush: the same take ten times teaches nothing
        if (m["jour"], m["rush"]) not in seen:
            seen.add((m["jour"], m["rush"]))
            unique.append(m)
    body = sorted((m for m in scored if m["corps"] >= MIN_ROLE), key=lambda m: (-m["corps"], -m["ouverture"]))
    fid = args.fiche.stem
    target = write_report(fid, fields, unique[:SHOWN], body[:SHOWN * 2], phrases, units(phrases, scored),
                          cost + phrase_cost)
    logger.info(f"{len(scored)} moments retenus, {len(phrases)} phrases ; {target}")


if __name__ == "__main__":
    main()
