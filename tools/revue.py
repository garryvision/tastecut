#!/usr/bin/env python3
"""The creator's review, shorter and measured (chantier C, 13 December 2026).

A review session: the versions waiting for the creator, opened one after the other in the HyperFrames app (rule of the
final videos); the creator speaks or types their remarks (VoiceType in the chat, or a voice memo given to `transcrire`); the
editing discussion files each remark in the right REVIEW.md with one of three verdicts; the session's length becomes
the « temps de revue par Reel » of the roadmap, which was never measured.

    python3 -I tools/revue.py liste                       # versions waiting for the creator
    python3 -I tools/revue.py attente --json              # the same list as JSON, read only (dashboard, page Revue)
    python3 -I tools/revue.py debut                       # start the clock, open the first version in the app
    python3 -I tools/revue.py suivante                    # open the next version of the session
    python3 -I tools/revue.py retour <montage> --version v02 --verdict valide|correction|refaire \\
        --texte "<ses mots exacts>" [--moment 12.5] [--correction "<ce qu'on fait>"] [--cause technique moment-mort]
    python3 -I tools/revue.py fin                         # stop the clock, minutes per Reel, registry rewritten
    python3 -I tools/revue.py transcrire <memo.m4a>       # local whisper (large-v3-turbo), French
    python3 -I tools/revue.py sujet <dossier> <sujet>     # sujet: of a REVIEW.md, groups a Reel's declinations
    python3 -I tools/revue.py sujets --json [--appliquer]  # subjects of every montage (sujets.py, step 10 B)

Verdicts: valide (postable as it is: statut validé, valide_le), correction (a small change, same angle), refaire
(the angle or the shots go back to orchestration). A v01 verdict also fills v01_postable: oui for valide, non otherwise,
unless --postable says it (a v01 was counted as postable although its last shot was removed).
A verdict other than valide needs --cause, one or more codes of retours.CAUSES (13 December 2026): they go to the
`refus` field of the front matter, and registre.py counts the refused versions per cause.
Waiting = « en cours », a final video of the last 7 days (barre_menus_infos.to_review, the same list as the menu bar
icon), and no remark yet on that version. Sessions: review/revues/<début>.json and review/revues/journal.jsonl.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from barre_menus_infos import to_review  # noqa: E402
from ecriture_partagee import locked_edit, replace_once  # noqa: E402
from retours import CAUSES, add_refusal, remarks_of  # noqa: E402
import sujets  # noqa: E402

SESSIONS = ROOT / "review/revues"
JOURNAL = SESSIONS / "journal.jsonl"
ROADMAP = Path(__file__).resolve().parent.parent / "ROADMAP.md"
METRIC_PREFIX = "| Temps de revue du créateur par Reel |"
VERDICTS = {"valide": "validé", "correction": "petite correction", "refaire": "à refaire"}
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
          "décembre")
TABLE_HEADER = "| Version | Moment | Retour formulé par le créateur | Verdict | Correction décidée |"
WHISPER_MODEL = Path.home() / ".cache/whisper-models/ggml-large-v3-turbo.bin"
VAD_MODEL = Path.home() / ".cache/whisper-models/ggml-silero-v5.1.2.bin"
HF_VERSION = (TOOLS / "templates/hyperframes-version.txt").read_text(encoding="utf-8").strip()

logger = logging.getLogger("revue")


def french_date(day: datetime) -> str:
    return f"{day.day}{'er' if day.day == 1 else ''} {MONTHS[day.month - 1]} {day.year}"


def waiting() -> list[dict]:
    """Waiting versions: the menu bar list, minus the versions that already have a remark in REVIEW.md."""
    out = []
    for item in to_review():
        review = Path(item["dossier"]) / "REVIEW.md"
        judged = {r["version"] for r in remarks_of(review)} if review.exists() else set()
        if item["version"] and item["version"] in judged:
            continue
        out.append(item)
    return sorted(out, key=lambda i: i["ts"])


def current_session() -> Path | None:
    # sessions only (YYYY-MM-DD-HHMM.json): YYYY-MM-DD.json is a day of the Personal OS « Table de montage » (table_montage.py)
    sessions = [p for p in sorted(SESSIONS.glob("2*.json")) if re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{4}", p.stem)]
    open_ones = [p for p in sessions if "fin" not in json.loads(p.read_text(encoding="utf-8"))]
    return open_ones[-1] if open_ones else None


def open_in_app(folder: str) -> None:
    subprocess.Popen(["npx", "--yes", f"hyperframes@{HF_VERSION}", "open", folder], cwd=folder,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def set_field(text: str, key: str, value: str) -> str:
    """Set one front matter field of a REVIEW.md (added before the closing --- when missing)."""
    head = re.match(r"---\n(.*?)\n---", text, re.S)
    if not head:
        return text
    body = head.group(1)
    line = f"{key}: {value}"
    body = re.sub(rf"^{re.escape(key)}:.*$", line, body, flags=re.M) if re.search(rf"^{re.escape(key)}:", body, re.M) else body + "\n" + line
    return f"---\n{body}\n---" + text[head.end():]


def file_remark(text: str, row: str, today: datetime) -> str:
    """Add the row to today's « Retour du créateur » section, created at the end when missing."""
    heading = f"## Retour du créateur, {french_date(today)} (revue groupée)"
    if heading not in text:
        return text.rstrip("\n") + f"\n\n{heading}\n\n{TABLE_HEADER}\n| --- | --- | --- | --- | --- |\n{row}\n"
    lines = text.split("\n")
    at = lines.index(heading) + 1
    while at < len(lines) and not lines[at].startswith("| ---"):
        at += 1
    while at + 1 < len(lines) and lines[at + 1].startswith("|"):
        at += 1
    return "\n".join(lines[: at + 1] + [row] + lines[at + 1:])


def find_montage(name: str) -> Path | None:
    """The edit folder named `name`, or ending with it, before any folder that only contains it.

    14 December 2026: « reveal-scotch-retrait » matched « reveal-scotch-retrait-vertical » first and the creator's
    verdict on the 16:9 went into the validated 9:16."""
    found = sorted(p for p in (ROOT / "edits").glob(f"*{name}*") if (p / "REVIEW.md").exists())
    for match in (lambda p: p.name == name, lambda p: p.name.endswith(f"-{name}"), lambda p: True):
        hit = next((p for p in found if match(p)), None)
        if hit is not None:
            return hit
    return None


def record(args: argparse.Namespace) -> None:
    folder = find_montage(args.montage)
    if folder is None:
        raise SystemExit(f"montage introuvable : {args.montage}")
    today, clean = datetime.now(), lambda s: (s or "").replace("|", "/").replace("\n", " ")
    row = (f"| {args.version} | {f'{args.moment:g} s' if args.moment is not None else 'ensemble'} | « {clean(args.texte)} » | "
           f"{VERDICTS[args.verdict]} | {clean(args.correction) or ('—' if args.verdict == 'valide' else 'à décider')} |")
    number = int(args.version.lstrip("v"))

    def transform(text: str) -> str:
        text = file_remark(text, row, today)
        shown = re.search(r"^versions:\s*(\d+)", text, re.M)
        if not shown or int(shown.group(1)) < number:
            text = set_field(text, "versions", str(number))
        if number == 1:
            postable = getattr(args, "postable", None) or ("oui" if args.verdict == "valide" else "non")
            text = set_field(text, "v01_postable", postable)
        if args.verdict == "valide":
            text = set_field(set_field(text, "statut", "validé"), "valide_le", today.strftime("%Y-%m-%d"))
        elif getattr(args, "cause", None):
            current = re.search(r"^refus:(.*)$", text, re.M)
            text = set_field(text, "refus", add_refusal(current.group(1).strip() if current else "", args.version, args.cause))
        return text

    locked_edit(folder / "REVIEW.md", transform)
    session = current_session()
    if session:
        data = json.loads(session.read_text(encoding="utf-8"))
        data.setdefault("verdicts", []).append({"montage": folder.name, "version": args.version, "verdict": args.verdict,
                                                "a": time.time()})
        session.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    logger.info(f"{folder.name} {args.version} : {VERDICTS[args.verdict]} ; REVIEW.md mis à jour")


def start() -> None:
    items = waiting()
    SESSIONS.mkdir(parents=True, exist_ok=True)
    session = SESSIONS / f"{datetime.now():%Y-%m-%d-%H%M}.json"
    session.write_text(json.dumps({"debut": time.time(), "a_revoir": items, "ouvertes": []}, ensure_ascii=False,
                                  indent=1), encoding="utf-8")
    logger.info(f"séance ouverte ({len(items)} version(s) à revoir) : {session.name}")
    show(items)
    next_version()


def next_version() -> None:
    session = current_session()
    if session is None:
        raise SystemExit("pas de séance ouverte : revue.py debut")
    data = json.loads(session.read_text(encoding="utf-8"))
    rest = [i for i in data["a_revoir"] if i["dossier"] not in data["ouvertes"]]
    if not rest:
        logger.info("toutes les versions de la séance sont ouvertes : revue.py fin quand les retours sont notés")
        return
    data["ouvertes"].append(rest[0]["dossier"])
    session.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    open_in_app(rest[0]["dossier"])
    logger.info(f"ouverte dans HyperFrames : {rest[0]['nom']} {rest[0]['version']} ({len(rest) - 1} après)")


def finish() -> None:
    session = current_session()
    if session is None:
        raise SystemExit("pas de séance ouverte")
    data = json.loads(session.read_text(encoding="utf-8"))
    data["fin"] = time.time()
    reels = {v["montage"] for v in data.get("verdicts", [])} or {i["dossier"] for i in data["a_revoir"]}
    minutes = (data["fin"] - data["debut"]) / 60
    data["minutes_par_reel"] = round(minutes / max(len(reels), 1), 1)
    session.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    with JOURNAL.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"seance": session.stem, "minutes": round(minutes, 1), "reels": len(reels),
                                 "minutes_par_reel": data["minutes_par_reel"]}, ensure_ascii=False) + "\n")
    update_metric()
    subprocess.run([sys.executable, "-I", str(TOOLS / "registre.py")], check=False)
    logger.info(f"séance close : {minutes:.0f} min pour {len(reels)} Reel(s), {data['minutes_par_reel']} min par Reel")


def update_metric() -> None:
    sessions = [json.loads(line) for line in JOURNAL.read_text(encoding="utf-8").splitlines() if line.strip()]
    per_reel = statistics.median(s["minutes_par_reel"] for s in sessions)
    value = f"{per_reel:.1f} min en médiane ({len(sessions)} séance(s), `tools/revue.py`)"

    def transform(text: str) -> str:
        line = next((l for l in text.split("\n") if l.startswith(METRIC_PREFIX)), None)
        if line is None:
            return text
        cells = line.split("|")
        cells[2] = f" {value} "
        return replace_once(line, "|".join(cells))(text)
    locked_edit(ROADMAP, transform)


def transcribe(audio: Path) -> None:
    wav = Path("/tmp") / f"revue-{int(time.time())}.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(audio), "-ar", "16000", "-ac", "1", str(wav)],
                   check=True)
    out = subprocess.run(["whisper-cli", "-m", str(WHISPER_MODEL), "-vm", str(VAD_MODEL), "--vad", "-l", "fr", "-nt",
                          "-f", str(wav)], text=True, capture_output=True, check=True).stdout
    wav.unlink(missing_ok=True)
    logger.info(out.strip())


def waiting_json() -> str:
    """The waiting list as JSON (nom, dossier, version, ts), read only: a dashboard « À revoir » block reads it
    instead of copying the logic (14 December 2026)."""
    return json.dumps(waiting(), ensure_ascii=False)


def set_subject(folder: Path, subject: str) -> bool:
    """Set `sujet:` in the REVIEW.md front matter with set_field, under its lock (step 10 B of a dashboard)."""
    subject = sujets.check_subject(subject)
    if sujets.front_matter(folder / "REVIEW.md") is None:
        raise SystemExit(f"{folder.name} : REVIEW.md sans en-tête, sujet non posé")
    changed = locked_edit(folder / "REVIEW.md", lambda text: set_field(text, "sujet", subject))
    logger.info(f"{folder.name} : sujet {subject}{'' if changed else ' (déjà posé)'}")
    return changed


def show(items: list[dict]) -> None:
    for item in items:
        logger.info(f"  {item['nom']} {item['version']} (rendue le {datetime.fromtimestamp(item['ts']):%d/%m à %H:%M})")
    if not items:
        logger.info("  aucune version n'attend the creator")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("liste", "debut", "suivante", "fin"):
        sub.add_parser(name)
    sub.add_parser("attente").add_argument("--json", action="store_true", help="la liste en JSON, sans rien écrire")
    ret = sub.add_parser("retour")
    ret.add_argument("montage", help="nom ou partie du nom du dossier edits/")
    ret.add_argument("--version", required=True, help="v01, v02…")
    ret.add_argument("--verdict", required=True, choices=list(VERDICTS))
    ret.add_argument("--texte", required=True, help="les mots exacts du créateur")
    ret.add_argument("--moment", type=float)
    ret.add_argument("--correction")
    ret.add_argument("--postable", choices=("oui", "non"), help="v01 : postable malgré une petite correction")
    ret.add_argument("--cause", nargs="+", choices=list(CAUSES), help="pourquoi la version est refusée (obligatoire hors valide)")
    sub.add_parser("transcrire").add_argument("audio", type=Path)
    subject = sub.add_parser("sujet")
    subject.add_argument("dossier", help="nom exact du dossier edits/")
    subject.add_argument("sujet", help="ex. 2026-07-03-savon-superstitieux")
    subjects = sub.add_parser("sujets")
    subjects.add_argument("--json", action="store_true", help="en JSON (sans --appliquer : rien n'est écrit)")
    subjects.add_argument("--appliquer", action="store_true", help="poser le sujet proposé dans les REVIEW.md propres")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "retour" and args.verdict != "valide" and not args.cause:
        parser.error(f"--cause est obligatoire pour un verdict {args.verdict} : {', '.join(CAUSES)}")
    actions = {"liste": lambda: show(waiting()), "debut": start,
               "attente": lambda: print(waiting_json()) if args.json else show(waiting()), "suivante": next_version, "fin": finish,
               "retour": lambda: record(args), "transcrire": lambda: transcribe(args.audio),
               "sujet": lambda: set_subject(sujets.montage_dir(ROOT, args.dossier), args.sujet),
               "sujets": lambda: sujets.show(sujets.report(ROOT, args.appliquer, set_subject), args.json)}
    actions[args.command]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
