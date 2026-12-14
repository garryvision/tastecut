#!/usr/bin/env python3
"""The night factory (chantier D1, 13 December 2026): a new filming day is ready for orchestration in the morning.

Each night at NIGHT_HOUR (launchd, `installer`), for every day of 01_RAW that arrived since the factory was installed
(or was added by hand), the steps that are not done yet run one after the other, at priority « nuit » in the
heavy-step queue (a step the creator waits for always passes first):
  1. proxies        rush_proxy.py (360p, 2 i/s, D-Log M → Rec.709)       derush/<day>/proxies.json
  2. transcription  transcribe_proxies.py (whisper on the proxies)          derush/<day>/words/
  3. planches       proxy_sheets.py (contact sheets)                        derush/<day>/planches/
  3b. description   shot_log.py, Qwen4 with the Whisper words (OpenRouter, about 0,09 $ per hour of rushes;
                    The creator agreed on 14 December 2026)                    derush/<day>/shotlog-*.json
  4. index          rush_search.py index (SentrySearch), off: INDEX_AT_NIGHT  ~/.sentrysearch
  5. faits          faits.py, a fact sheet with every rush and its time     derush/<day>/FAITS.md
  6. catalogue      catalogue.py construire: the day's moments in the rush catalogue  derush/catalogue.sqlite
Undated folders (2025, 14 December 2026): key `YYYY-<folder>` as in carte_rushs.py, added by hand; every video
(rush_proxy.py --tout), proxies always redone (cached chunks kept), no fact sheet; dated days go first.
After the days: reserve_vues.py construire --images, the pool of the best moments across all days (review/reserve-vues.md).
Without the rush disk (13 December 2026), a day whose proxies are already on the Mac still gets its transcription,
contact sheets and index; its proxies and fact sheet wait for the disk (they read the DJI files). It only starts on mains power, keeps the Mac awake while it works (caffeinate), starts no new step after STOP_HOUR,
and sends one notification per day ready or step failed. State: review/usine-nuit/etat.json.

    python3 -I tools/usine_nuit.py etat                     # days waiting and done, step by step
    python3 -I tools/usine_nuit.py ajouter 2026-12-14       # a day to process (also an older one)
    python3 -I tools/usine_nuit.py ajouter "2025-ASIE DERUSH ALAN"   # an undated folder, key as in carte_rushs.py
    python3 -I tools/usine_nuit.py nuit [--essai] [--maintenant]   # --essai: plan only; --maintenant: now, any hour
    python3 -I tools/usine_nuit.py installer                # launchd agent com.tastecut.night-factory at NIGHT_HOUR

The Mac must be awake at NIGHT_HOUR (launchd runs a missed job at the next wake). Not done here: stability of each
rush (needs 30 i/s, the proxies have 2) and montages at night (only once fact sheets have raised the v01 rate).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from faits import RAW_ROOT, init_sheet  # noqa: E402

STATE = ROOT / "review/usine-nuit/etat.json"
LOG = ROOT / "review/usine-nuit/nuit.log"
NIGHT_HOUR = 1
STOP_HOUR = 8            # no new step from 8 h: the Mac is the creator's in the day
NIGHT_START = 22         # the night window opens at 22 h
PRIORITY_ENV = {"ATELIER_HEAVY_PRIORITE": "nuit"}
DAY_DIR_LEN = 5          # MM_DD
SECONDS_PER_HOUR = 3600
DISK_STEPS = ("proxies", "faits")   # read the DJI files of 01_RAW
DERUSH = ROOT / "derush"
DATED = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Off since 13 December 2026: on the 27 April day the index found the rush of a validated shot in its first 10 results
# 36 % of the time, about what 10 random chunks give (rush_search.py eval), for about 1 s of machine per s of footage.
INDEX_AT_NIGHT = False
# Bench of 14 December 2026 (vault « Cartographie des rushs… »): Qwen4 + Whisper as good as Qwen3.8-Omni-Flash, 1/3 of the price.
DESCRIPTION = ["--model", "qwen/qwen4-35b-a3b", "--transcription", "--fournisseur", "Alibaba", "--paralleles", "6"]

logger = logging.getLogger("usine_nuit")


def dated(day: str) -> bool:
    return bool(DATED.match(day))


def raw_dir(day: str) -> Path:
    if not dated(day):
        return RAW_ROOT / day[:4] / day[5:]
    return RAW_ROOT / day[:4] / day[5:7] / f"{day[5:7]}_{day[8:10]}"


def label(day: str) -> str:
    return f"du {day[8:10]}/{day[5:7]}" if dated(day) else day[5:].strip()


def proxy_options(day: str) -> list[str]:
    return [] if dated(day) else ["--tout"]


def steps(day: str) -> list[tuple[str, list[str] | None]]:
    """Name and command of each step; None = done in this process (fact sheet)."""
    out = ROOT / "derush" / day
    heavy = [sys.executable, "-I", str(TOOLS / "heavy.py"), "--priorite", "nuit"]
    return [(name, cmd) for name, cmd in [
        ("proxies", heavy + ["--voie", "encodage", "--label", f"nuit-proxy {day}", "--",
                             sys.executable, "-I", str(TOOLS / "rush_proxy.py"), str(raw_dir(day)), "--day", day]
                    + proxy_options(day)),
        ("transcription", heavy + ["--voie", "ia", "--label", f"nuit-transcription {day}", "--", "nice", "-n", "15",
                                   sys.executable, "-I", str(TOOLS / "transcribe_proxies.py"), day, "--out", str(out / "words")]),
        ("description", [sys.executable, "-I", str(TOOLS / "shot_log.py"), "--day", day] + DESCRIPTION),
        ("planches", heavy + ["--voie", "leger", "--label", f"nuit-planches {day}", "--",
                              sys.executable, "-I", str(TOOLS / "proxy_sheets.py"), day, "--out", str(out / "planches")]),
        ("index", [sys.executable, "-I", str(TOOLS / "rush_search.py"), "index", day]),  # takes the ia lane itself
        ("faits", None),
        ("catalogue", [sys.executable, "-I", str(TOOLS / "catalogue.py"), "construire", day]),
    ] if (INDEX_AT_NIGHT or name != "index") and (dated(day) or name != "faits")]


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"depuis": time.time(), "jours": {}}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def new_days(since: float) -> list[str]:
    """Days of 01_RAW holding a DJI file written after `since` (the factory's installation)."""
    found = []
    year_from = datetime.fromtimestamp(since).year
    for year in sorted(p for p in RAW_ROOT.glob("[0-9][0-9][0-9][0-9]") if int(p.name) >= year_from):
        for folder in sorted(year.glob("*/*")):
            if len(folder.name) != DAY_DIR_LEN or "_" not in folder.name:
                continue
            if any(f.stat().st_mtime > since for f in folder.glob("DJI_*")):
                found.append(f"{year.name}-{folder.name[:2]}-{folder.name[3:]}")
    return found


def pending(state: dict) -> list[str]:
    days = set(state["jours"]) | (set(new_days(state["depuis"])) if RAW_ROOT.exists() else set())
    return sorted((d for d in days if not all(s in state["jours"].get(d, {}).get("faites", {}) for s, _ in steps(d))), key=lambda d: (not dated(d), d))


def day_summary(day: str) -> str:
    manifest = ROOT / "derush" / day / "proxies.json"
    if not manifest.exists():
        return ""
    chunks = json.loads(manifest.read_text(encoding="utf-8"))
    rushes = {c["rush"]: c.get("rush_duration", 0) for c in chunks}
    hours, rest = divmod(int(sum(rushes.values())), SECONDS_PER_HOUR)
    return f"{len(rushes)} rushs, {hours} h {rest // 60:02d}"


def proxies_ready(day: str) -> bool:
    return dated(day) and (DERUSH / day / "proxies.json").exists()


def run_step(day: str, name: str, cmd: list[str] | None) -> int:
    if cmd is None:
        init_sheet(day, [day], ROOT / "derush" / day / "FAITS.md")
        return 0
    with LOG.open("a", encoding="utf-8") as log:
        log.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M} {day} {name}\n")
        log.flush()
        return subprocess.run(cmd, cwd=ROOT, env={**os.environ, **PRIORITY_ENV}, stdout=log, stderr=subprocess.STDOUT,
                              check=False).returncode


def notify(title: str, body: str, href: str | None, failed: bool = False) -> None:
    try:
        from heavy_notify import send
        send(title, body, href, failed)
    except Exception:  # a missed notification must not stop the night
        logger.exception("notification impossible")


def on_mains() -> bool:
    return "AC Power" in subprocess.run(["pmset", "-g", "batt"], text=True, capture_output=True, check=False).stdout


def too_late(now_mode: bool) -> bool:
    """Outside the night window (NIGHT_START to STOP_HOUR): a job missed at 1 h and run at a 15 h wake does nothing."""
    return not now_mode and not in_night(datetime.now().hour)


def in_night(hour: int) -> bool:
    return hour >= NIGHT_START or hour < STOP_HOUR


def process_day(state: dict, day: str, now_mode: bool, disk: bool = True) -> bool:
    """Run the missing steps of a day; False when the night must stop (late, or a step failed).

    Without the disk, proxies already on the Mac count as done and the fact sheet waits (`waiting`)."""
    record = state["jours"].setdefault(day, {"faites": {}})
    waiting, ran = [], False
    for name, cmd in steps(day):
        if name in record["faites"]:
            continue
        if name == "proxies" and proxies_ready(day):  # already made: no wait behind the encodes of other tabs
            record["faites"][name] = {"fin": datetime.now().isoformat(timespec="minutes"), "duree_s": 0, "deja": True}
            save_state(state)
            continue
        if not disk and name in DISK_STEPS:
            waiting.append(name)
            continue
        if too_late(now_mode):
            return False
        started = time.time()
        code = run_step(day, name, cmd)
        if code != 0:
            record["echec"] = {"etape": name, "code": code, "le": datetime.now().isoformat(timespec="minutes")}
            save_state(state)
            notify(f"Usine de nuit : échec {name} du {day}", f"code {code} ; journal review/usine-nuit/nuit.log",
                   f"file://{LOG}", failed=True)
            return False
        record["faites"][name] = {"fin": datetime.now().isoformat(timespec="minutes"), "duree_s": round(time.time() - started)}
        record.pop("echec", None)
        save_state(state)
        ran = True
    if waiting:
        if ran:
            notify(f"Journée {label(day)} avancée", f"{day_summary(day)} ; reste {', '.join(waiting)} "
                   "(disque des rushs absent)", f"file://{DERUSH / day}")
        return True
    notify(f"Journée {label(day)} prête", f"{day_summary(day)} ; fiche de faits à corriger en orchestration",
           f"file://{ROOT / 'derush' / day}")
    return True


def night(dry: bool, now_mode: bool) -> int:
    state = load_state()
    todo = pending(state)
    if dry:
        for day in todo:
            missing = [s for s, _ in steps(day) if s not in state["jours"].get(day, {}).get("faites", {})]
            logger.info(f"{day} : {', '.join(missing)}")
        logger.info("rien à faire" if not todo else f"{len(todo)} journée(s)")
        return 0
    if not todo or too_late(now_mode):
        return 0
    if not now_mode and not on_mains():
        logger.info("sur batterie : la nuit attend le secteur")
        return 0
    disk = RAW_ROOT.exists()
    if not disk:
        todo = [d for d in todo if proxies_ready(d)]
        if not todo:
            notify("Usine de nuit : disque des rushs absent", str(RAW_ROOT), None, failed=True)
            return 1
    awake = subprocess.Popen(["caffeinate", "-i", "-s", "-w", str(os.getpid())])
    try:
        for day in todo:
            if not process_day(state, day, now_mode, disk):
                break
        run_step("toutes", "reserve", [sys.executable, "-I", str(TOOLS / "reserve_vues.py"), "construire", "--images"])
    finally:
        awake.terminate()
    return 0


def show_state() -> None:
    state = load_state()
    logger.info(f"installée le {datetime.fromtimestamp(state['depuis']):%d/%m/%Y %H:%M} ; disque des rushs "
                f"{'présent' if RAW_ROOT.exists() else 'absent'}")
    for day in sorted(set(state["jours"]) | set(pending(state))):
        done = state["jours"].get(day, {}).get("faites", {})
        cells = [f"{s} {'✓' if s in done else '·'}" for s, _ in steps(day)]
        failure = state["jours"].get(day, {}).get("echec")
        logger.info(f"{day} : {'  '.join(cells)}" + (f"  ÉCHEC {failure['etape']} ({failure['le']})" if failure else ""))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("etat")
    sub.add_parser("ajouter").add_argument("jour", help="AAAA-MM-JJ, ou AAAA-<dossier> pour un dossier sans date")
    run = sub.add_parser("nuit")
    run.add_argument("--essai", action="store_true", help="dire ce qui serait fait, sans rien lancer")
    run.add_argument("--maintenant", action="store_true", help="lancer tout de suite, à toute heure, même sur batterie")
    sub.add_parser("installer")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "etat":
        show_state()
    elif args.command == "ajouter":
        if RAW_ROOT.exists() and not raw_dir(args.jour).is_dir():
            raise SystemExit(f"dossier introuvable : {raw_dir(args.jour)}")
        state = load_state()
        state["jours"].setdefault(args.jour, {"faites": {}})
        save_state(state)
        logger.info(f"{args.jour} ajoutée")
    elif args.command == "installer":
        from usine_nuit_agent import install
        install(LOG, NIGHT_HOUR)
        save_state(load_state())
    else:
        return night(args.essai, args.maintenant)
    return 0


if __name__ == "__main__":
    sys.exit(main())
