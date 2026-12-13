#!/usr/bin/env python3
"""Queue of the heavy steps, seen and fed from an editing session (13 December 2026, the creator: « un système de files
d'attente … pour les prochaines fois où je vais monter avec toi »). The queue itself is tools/heavy.py (three lanes,
order of arrival, memory guard, measures); this script is how a session uses it.

    python3 -I tools/file_attente.py etat                  # what runs and waits in each lane, with clock times
    python3 -I tools/file_attente.py ajouter --label "rendu x-v02" -- npx --yes hyperframes@<version> render -o renders/x.mp4
    python3 -I tools/file_attente.py attendre <id>         # blocks until the step ends (run_in_background), log tail + code
    python3 -I tools/file_attente.py capacite              # how many montages at once, from review/heavy-journal.jsonl

ajouter returns at once with an id: the step runs detached from the tab (a closed VS Code tab or a finished Claude
reply does not kill it), in the folder it was sent from, through heavy.py. The same command (same folder, same
arguments) already waiting is not sent twice: ajouter gives back the waiting one's id. Records and output:
review/file-attente/<id>.json and <id>.log. In a session: ajouter, then attendre <id> with run_in_background, so the
reply comes as a notification; `etat` before sending a heavy step tells how long it will wait.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from heavy import command_key, run_command  # noqa: E402
from barre_menus_infos import estimate  # noqa: E402
from heavy_journal import entries, estimate_s, kind, swap_used_mb  # noqa: E402
from heavy_queue import LANES, alive, holder, infer_lane, legacy_waiters, memory_free_pct, tickets  # noqa: E402

JOBS_DIR = Path(__file__).resolve().parent.parent / "review/file-attente"
WAIT_POLL_S = 5
WAIT_LOG_EVERY_S = 300
TAIL_LINES = 20
RECENT_S = 24 * 3600
WAITING_STATES = ("attente", "en cours", "démarre")

logger = logging.getLogger("file_attente")


def job_path(job_id: str, suffix: str = ".json") -> Path:
    return JOBS_DIR / f"{job_id}{suffix}"


def read_job(job_id: str) -> dict:
    path = job_path(job_id)
    if not path.exists():
        raise SystemExit(f"travail inconnu : {job_id} (voir `file_attente.py etat`)")
    return json.loads(path.read_text(encoding="utf-8"))


def write_job(job: dict) -> None:
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    job_path(job["id"]).write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")


def job_state(job: dict) -> str:
    if "code" in job:
        return "fini" if job["code"] == 0 else f"échoué (code {job['code']})"
    pid = int(job.get("pid", 0))
    if not pid or not alive(pid):
        return "interrompu"
    if any(int(t["pid"]) == pid for _, t in tickets(job["voie"])):
        return "attente"
    return "en cours" if int(holder(job["voie"]).get("pid", 0)) == pid else "démarre"


def jobs(recent_s: float = RECENT_S) -> list[dict]:
    if not JOBS_DIR.is_dir():
        return []
    found = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(JOBS_DIR.glob("*.json"))]
    return [j for j in found if time.time() - j.get("ajoute_ts", 0) < recent_s]


def cmd_ajouter(args: argparse.Namespace) -> int:
    cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if not cmd:
        raise SystemExit("commande manquante : file_attente.py ajouter --label '<type> <détail>' -- <commande>")
    label = args.label or " ".join(cmd)[:80]
    key = command_key(cmd, str(Path.cwd()))
    twin = next((j for j in jobs() if j["cle"] == key and job_state(j) == "attente"), None)
    if twin:
        logger.info(f"{twin['id']}  (la même commande attend déjà : pas envoyée deux fois)")
        return 0
    job_id = f"{time.strftime('%m%d-%H%M%S')}-{kind(label)}-{os.getpid()}"  # pid: unique within the second
    job = {"id": job_id, "label": label, "cmd": cmd, "cwd": str(Path.cwd()), "cle": key,
           "voie": args.voie or infer_lane(f"{label} {' '.join(cmd)}"),
           "ajoute": time.strftime("%H:%M:%S"), "ajoute_ts": time.time(), "log": str(job_path(job_id, ".log"))}
    write_job(job)
    with job_path(job_id, ".log").open("w", encoding="utf-8") as log:
        env = {**os.environ, **({"ATELIER_HEAVY_PRIORITE": args.priorite} if args.priorite else {})}
        proc = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), "_executer", job_id], env=env,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    job["pid"] = proc.pid
    write_job(job)
    logger.info(job_id)
    return 0


def cmd_executer(job_id: str) -> int:
    """Detached runner: hold the lane through heavy.py, run, record the exit code."""
    job = read_job(job_id)
    code = run_command(job["label"], job["voie"], job["cmd"])
    job = read_job(job_id)
    job.update(code=code, fin=time.strftime("%H:%M:%S"))
    write_job(job)
    return code


def cmd_attendre(job_id: str) -> int:
    waited, job = 0, read_job(job_id)
    while job_state(job) in WAITING_STATES:
        if waited and waited % WAIT_LOG_EVERY_S == 0:
            logger.info(f"{job['label']} : {job_state(job)} depuis {waited // 60} min")
        time.sleep(WAIT_POLL_S)
        waited += WAIT_POLL_S
        job = read_job(job_id)
    log_lines = Path(job["log"]).read_text(encoding="utf-8", errors="replace").splitlines()
    for line in log_lines[-TAIL_LINES:]:
        logger.info(line)
    logger.info(f"--- {job['label']} : {job_state(job)} (journal complet : {job['log']})")
    return job.get("code", 1) if isinstance(job.get("code"), int) else 1


def clock(ts: float | None) -> str:
    return "?" if ts is None else time.strftime("%H:%M", time.localtime(ts))


def lane_view(lane: str, legacy: bool = True) -> dict:
    """The lane as data: running step and queue with estimated clock times (None when a kind has no measure).
    legacy=False skips the search for steps started before the queues (lsof, 2 to 3 s per lane on a loaded Mac):
    the menu bar icon, refreshed every 10 s, leaves it out. A step's duration is the last same step of the same
    montage when there is one (a render's length depends on the video: 51 s to 5 min), else the kind's median."""
    h, journal = holder(lane), entries()

    def duration(label: str, cwd: str | None) -> float | None:
        return estimate(journal, kind(label), cwd) or estimate_s(kind(label))

    view = {"voie": lane, "en_cours": None, "file": [], "anciennes": legacy_waiters(lane) if legacy else []}
    end: float | None = time.time()
    if h:
        est = duration(h["label"], h.get("cwd"))
        end = max(h["debut"] + est, time.time()) if est is not None and "debut" in h else None
        view["en_cours"] = {"label": h["label"], "depuis": h.get("depuis", "?")[:5], "debut": h.get("debut"), "fin": end,
                             "cwd": h.get("cwd")}
    for _, t in tickets(lane):
        est = duration(t["label"], t.get("cwd"))
        start, end = end, (end + est if end is not None and est is not None else None)
        view["file"].append({"label": t["label"], "arrivee": t["arrivee"][:5], "depart": start, "fin": end,
                             "cwd": t.get("cwd")})
    return view


def lane_lines(lane: str) -> list[str]:
    view = lane_view(lane)
    lines, run = [f"File {lane} ({LANES[lane]})"], view["en_cours"]
    lines.append(f"  en cours : {run['label']} depuis {run['depuis']}, fin vers {clock(run['fin'])}" if run else "  libre")
    for position, item in enumerate(view["file"], start=1):
        lines.append(f"  {position}. {item['label']} (arrivé {item['arrivee']}) : départ vers {clock(item['depart'])}, "
                     f"fin vers {clock(item['fin'])}")
    if view["anciennes"]:
        lines.append(f"  + lancées avant les files, ordre non garanti : {'; '.join(view['anciennes'])}")
    return lines


def show_etat() -> None:
    for lane in LANES:
        for line in lane_lines(lane):
            logger.info(line)
    logger.info(f"Mémoire libre {memory_free_pct()} %, swap {(swap_used_mb() or 0) / 1024:.1f} Go. "
                "Heures estimées sur les durées médianes du journal ; « ? » tant qu'un type n'a pas de mesure.")
    sent = jobs()
    if sent:
        logger.info("Envoyés par file_attente.py (24 h) :")
        for j in sent:
            logger.info(f"  {j['id']}  {job_state(j):<18} {j['label']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("etat", help="ce qui tourne et attend, avec les heures")
    add = sub.add_parser("ajouter", help="envoyer une étape lourde, rend la main tout de suite")
    add.add_argument("--label", help="'<type> <détail>' (rendu x-v02, snapshots x, index rushs <jour>)")
    add.add_argument("--voie", choices=list(LANES))
    add.add_argument("--priorite", choices=["revue", "travail", "nuit"], help="revue passe avant travail, nuit attend")
    add.add_argument("cmd", nargs=argparse.REMAINDER)
    sub.add_parser("attendre", help="attendre la fin d'un travail").add_argument("id")
    sub.add_parser("capacite", help="combien de montages en même temps, d'après les mesures")
    sub.add_parser("_executer").add_argument("id")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "etat":
        show_etat()
        return 0
    if args.command == "capacite":
        from heavy_capacite import report
        for line in report():
            logger.info(line)
        return 0
    if args.command == "ajouter":
        return cmd_ajouter(args)
    return cmd_executer(args.id) if args.command == "_executer" else cmd_attendre(args.id)


if __name__ == "__main__":
    sys.exit(main())
