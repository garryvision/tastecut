#!/usr/bin/env python3
"""Facts of a filming day, and the checks they allow (chantier B1-B2, 13 December 2026).

Why: the edits the creator rejected for good were wrong about the material, not about a cut: rushes out of order (the
last workshop), two different works cut as one before/after (the exploding door), an ironic sentence taken
seriously (the tape reveal), no context for a stranger (mycelium). The rule existed in writing; nothing checked it.

The fact sheet `review/<bloc>/FAITS.md` has two tables, filled in orchestration from the contact sheets and the
transcripts, then corrected by the creator in two minutes:
- rushes: `| Rush | Tourné | Œuvre | Étape | Réservé |`, Rush as `AAAA-MM-JJ NNNN`, Tourné read from the DJI file
  name, Œuvre a short id (same id = same piece), Réservé a reason (privé, tee-shirts…) or empty;
- phrases: `| Rush | Moment (s) | Phrase | Ton |`, Ton sincère, ironique, blague or second degré.

A plan names its sheets with `"faits": ["review/<bloc>/FAITS.md"]` (paths from the workspace root). Checks run by
edit_lint.py (`check_facts`); with `"faits"` they block, without it they only warn, so montages started before this
tool are not stopped:
- chronology (no sheet needed: the DJI file names give the shooting time): a shot filmed before the previous one,
  unless the shot says `"ordre": "flashback"` or the plan `"chronologie": "libre"`;
- one work: shots of two works, unless the plan lists them in `"oeuvres"` (a studio tour, a series on purpose);
- reserved rushes: never in a montage;
- tone: a sentence marked ironic or a joke inside a shot or a voice clip → look at it;
- context: the plan says in `"contexte"` what a stranger must know and which shot gives it.

    python3 -I tools/faits.py init <bloc> --jour 2026-07-05 [--jour …]   # FAITS.md with every rush and its time
    python3 -I tools/faits.py lire review/<bloc>/FAITS.md                 # parsed sheet, to check its form
    python3 -I tools/faits.py verifier edits/<projet>/plan.json           # the checks alone
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_ROOT = Path.home() / "Movies" / "Rushes"
DJI_NAME = re.compile(r"DJI_(\d{14})_(\d{4})_")
SELECT_NAME = re.compile(r"^(\d{4})-(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)")
RUSH_KEY = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{4})$")
DOUBTFUL_TONES = ("ironique", "blague", "second degré", "second degre")
CHRONO_SLACK_S = 1.0     # two shots of the same instant cut back and forth are not a reversal
MATCH_TOLERANCE_S = 0.01
RUSH_HEADER = "| Rush | Tourné | Œuvre | Étape | Réservé |"
PHRASE_HEADER = "| Rush | Moment (s) | Phrase | Ton |"

logger = logging.getLogger("faits")


def table_rows(text: str, header: str) -> list[list[str]]:
    lines = text.split("\n")
    if header not in lines:
        return []
    rows = []
    for line in lines[lines.index(header) + 1:]:
        if not line.startswith("|"):
            break
        if not line.startswith("| ---"):
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def read_sheet(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    rushes = {r[0]: {"tourne": r[1], "oeuvre": r[2], "etape": r[3], "reserve": r[4] if len(r) > 4 else ""}
              for r in table_rows(text, RUSH_HEADER) if RUSH_KEY.match(r[0])}
    phrases = []
    for r in table_rows(text, PHRASE_HEADER):
        try:
            phrases.append({"rush": r[0], "moment": float(r[1].replace(",", ".")), "phrase": r[2], "ton": r[3].lower()})
        except (ValueError, IndexError):
            continue
    return {"rushes": rushes, "phrases": phrases}


def raw_time(raw_name: str) -> tuple[str, datetime] | None:
    """Rush key `AAAA-MM-JJ NNNN` and start time, read from a DJI file name."""
    m = DJI_NAME.search(raw_name)
    if not m:
        return None
    start = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
    return f"{start:%Y-%m-%d} {m.group(2)}", start


def selections(project: Path) -> list[dict]:
    rows = []
    for path in sorted(project.glob("selection*.csv")):
        with path.open(encoding="utf-8", newline="") as handle:
            rows += [r for r in csv.DictReader(handle) if r.get("source")]
    return rows


def raw_of_select(src: str, rows: list[dict]) -> tuple[str, datetime, float] | None:
    """Rush key, rush start time and source in-point of a select, through the project's selection*.csv."""
    m = SELECT_NAME.match(Path(src).name.replace("-stab", ""))
    if not m:
        return None
    code, start_s, end_s = m.group(1), float(m.group(2)), float(m.group(3))
    for row in rows:
        found = raw_time(Path(row["source"]).name)
        try:
            same_span = abs(float(row["in_s"]) - start_s) < MATCH_TOLERANCE_S and abs(float(row["out_s"]) - end_s) < MATCH_TOLERANCE_S
        except (KeyError, ValueError):
            continue
        if found and same_span and found[0][-3:] == code[-3:]:
            return found[0], found[1], start_s
    return None


def placed(plan: dict, project: Path) -> list[dict]:
    """Each shot with its rush key and the moment it was filmed (None when the select cannot be traced)."""
    rows, out = selections(project), []
    for shot in plan.get("shots", []):
        traced = raw_of_select(shot.get("src", ""), rows)
        if traced:
            key, start, source_in = traced
            moment = source_in + float(shot.get("in", 0))
            out.append({**shot, "rush": key, "filme": start + timedelta(seconds=moment), "source_in": moment})
        else:
            out.append({**shot, "rush": None, "filme": None, "source_in": None})
    return out


def merged_sheets(plan: dict) -> dict:
    sheet = {"rushes": {}, "phrases": []}
    for rel in plan.get("faits", []):
        path = ROOT / rel
        if path.exists():
            part = read_sheet(path)
            sheet["rushes"].update(part["rushes"])
            sheet["phrases"] += part["phrases"]
    return sheet


def check_chronology(plan: dict, shots: list[dict], level: str, out: list[tuple]) -> None:
    if plan.get("chronologie") == "libre":
        return
    previous = None
    for shot in shots:
        if shot["filme"] is None or shot.get("sync") or shot.get("ordre") == "flashback":
            continue
        if previous and (previous["filme"] - shot["filme"]).total_seconds() > CHRONO_SLACK_S:
            out.append((level, 0, f"chronologie : {shot['id']} ({shot['filme']:%d/%m %H:%M}) est filmé avant "
                                  f"{previous['id']} ({previous['filme']:%d/%m %H:%M}) ; ordre honnête, ou "
                                  "\"ordre\": \"flashback\" sur le plan, ou \"chronologie\": \"libre\" sur le montage"))
        previous = shot


def check_works(plan: dict, shots: list[dict], sheet: dict, out: list[tuple]) -> None:
    works = {}
    for shot in shots:
        fact = sheet["rushes"].get(shot["rush"] or "", {})
        if fact.get("reserve"):
            out.append(("ERREUR", 0, f"rush réservé : {shot['id']} ({shot['rush']}) : {fact['reserve']}"))
        if fact.get("oeuvre"):
            works.setdefault(fact["oeuvre"], []).append(shot["id"])
    declared = set(plan.get("oeuvres", []))
    if len(works) > 1 and not set(works) <= declared:
        detail = " ; ".join(f"{w} : {', '.join(ids)}" for w, ids in works.items())
        out.append(("ERREUR", 0, f"plusieurs œuvres dans un même montage ({detail}) : une seule œuvre de bout en bout, "
                                 "ou les lister dans \"oeuvres\" si c'est voulu (visite d'atelier, série)"))


def check_tone(plan: dict, shots: list[dict], sheet: dict, out: list[tuple]) -> None:
    spans = [(s["rush"], s["source_in"], s["source_in"] + float(s.get("dur", 0)), s["id"])
             for s in shots if s["rush"] and s.get("audio", True)]
    for phrase in sheet["phrases"]:
        if not any(t in phrase["ton"] for t in DOUBTFUL_TONES):
            continue
        for rush, start, end, shot_id in spans:
            if rush == phrase["rush"] and start <= phrase["moment"] <= end:
                out.append(("ATTENTION", 0, f"ton {phrase['ton']} dans {shot_id} : « {phrase['phrase']} » ; "
                                            "vérifier qu'elle n'est pas prise au premier degré"))


def check_facts(plan: dict, project: Path, out: list[tuple]) -> None:
    """Called by edit_lint.py; blocks with a fact sheet, warns without one."""
    shots = placed(plan, project)
    has_sheet = bool(plan.get("faits"))
    check_chronology(plan, shots, "ERREUR" if has_sheet else "ATTENTION", out)
    if not has_sheet:
        out.append(("ATTENTION", 0, "faits : pas de fiche de faits (\"faits\" dans le plan, tools/faits.py init)"))
    else:
        sheet = merged_sheets(plan)
        check_works(plan, shots, sheet, out)
        check_tone(plan, shots, sheet, out)
    if not plan.get("contexte"):
        out.append(("ATTENTION", 0, "contexte : dire dans \"contexte\" ce qu'un inconnu doit savoir et le plan qui le "
                                    "donne ({\"phrase\": \"…\", \"plan\": \"<id>\"})"))


def init_sheet(bloc: str, days: list[str], path: Path | None = None) -> Path:
    path = path or ROOT / "review" / bloc / "FAITS.md"
    existing = read_sheet(path)["rushes"] if path.exists() else {}
    rows = []
    for day in days:
        folder = RAW_ROOT / day[:4] / day[5:7] / f"{day[5:7]}_{day[8:10]}"
        for raw in sorted(folder.glob("DJI_*")):
            found = raw_time(raw.name)
            if found and found[0] not in existing:
                rows.append(f"| {found[0]} | {found[1]:%H:%M} |  |  |  |")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# Faits du bloc {bloc}\n\nUne ligne par rush. Œuvre : un identifiant court, le même pour une "
                        "même pièce. Réservé : la raison (privé, tee-shirts…). Le créateur corrige en orchestration.\n\n"
                        f"{RUSH_HEADER}\n| --- | --- | --- | --- | --- |\n" + "\n".join(rows) +
                        f"\n\n## Phrases au ton particulier\n\n{PHRASE_HEADER}\n| --- | --- | --- | --- |\n",
                        encoding="utf-8")
    elif rows:
        text = path.read_text(encoding="utf-8").split("\n")
        at = text.index(RUSH_HEADER) + 2
        while at < len(text) and text[at].startswith("|"):
            at += 1
        path.write_text("\n".join(text[:at] + rows + text[at:]), encoding="utf-8")
    logger.info(f"{path} : {len(rows)} rush(s) ajouté(s)")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("bloc")
    init.add_argument("--jour", action="append", required=True, help="AAAA-MM-JJ, répétable")
    sub.add_parser("lire").add_argument("fiche", type=Path)
    sub.add_parser("verifier").add_argument("plan", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "init":
        init_sheet(args.bloc, args.jour)
    elif args.command == "lire":
        logger.info(json.dumps(read_sheet(args.fiche), ensure_ascii=False, indent=1))
    else:
        out: list[tuple] = []
        check_facts(json.loads(args.plan.read_text(encoding="utf-8")), args.plan.resolve().parent, out)
        for level, _, text in out:
            logger.info(f"{level} {text}")
        return 1 if any(level == "ERREUR" for level, _, _ in out) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
