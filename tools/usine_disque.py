"""Rush disk of the night factory (14 December 2026, the creator: « faut qu'elle détecte quand il n'y a pas le disque dur »).

The proxies and the fact sheet of a day read the DJI files of 01_RAW on the rush disk; every other step works from the
proxies already on the Mac. This module says whether the disk is there, what waits for it, and reminds the creator in the
evening (REMINDER_HOUR, launchd `com.tastecut.night-reminder`) to plug it in before the night, while there is still time.

    python3 -I tools/usine_nuit.py rappel              # notify now if the disk is missing and work waits for it
    python3 -I tools/usine_nuit.py installer-rappel    # the evening reminder, each day at REMINDER_HOUR h 30
"""

from __future__ import annotations

import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from faits import RAW_ROOT

logger = logging.getLogger("usine_nuit")

REMINDER_HOUR = 21
REMINDER_MINUTE = 30
VOLUME = Path(*RAW_ROOT.parts[:3])          # the footage disk, /Volumes/<name>
AGENT = Path.home() / "Library/LaunchAgents/com.tastecut.night-reminder.plist"
SCRIPT = Path(__file__).resolve().parent / "usine_nuit.py"
SHOWN_DAYS = 4
DAY_DIR_LEN = 5          # MM_DD


def new_days(raw_root: Path, since: float) -> list[str]:
    """Days of 01_RAW holding a DJI file written after `since` (the factory's installation)."""
    found = []
    year_from = datetime.fromtimestamp(since).year
    for year in sorted(p for p in raw_root.glob("[0-9][0-9][0-9][0-9]") if int(p.name) >= year_from):
        for folder in sorted(year.glob("*/*")):
            if len(folder.name) != DAY_DIR_LEN or "_" not in folder.name:
                continue
            if any(f.stat().st_mtime > since for f in folder.glob("DJI_*")):
                found.append(f"{year.name}-{folder.name[:2]}-{folder.name[3:]}")
    return found


def disk_state() -> str:
    """'present', 'absent', or 'sans-dossier' when the volume is mounted but 01_RAW moved or was renamed."""
    if RAW_ROOT.is_dir():
        return "present"
    return "sans-dossier" if VOLUME.is_dir() else "absent"


def disk_text() -> str:
    return {"present": "disque des rushs présent",
            "absent": f"disque des rushs absent ({VOLUME.name} non branché)",
            "sans-dossier": f"{VOLUME.name} branché mais dossier introuvable : {RAW_ROOT}"}[disk_state()]


def waiting(state: dict, todo: list[str], steps, proxies_ready, disk_steps: tuple[str, ...]) -> dict[str, list[str]]:
    """Days whose next disk step cannot run: {'proxies': [...], 'faits': [...]}; empty when the disk is there."""
    out: dict[str, list[str]] = {name: [] for name in disk_steps}
    if disk_state() == "present":
        return out
    for day in todo:
        done = state["jours"].get(day, {}).get("faites", {})
        for name, _ in steps(day):
            if name in disk_steps and name not in done and not (name == "proxies" and proxies_ready(day)):
                out[name].append(day)
    return out


def summary(wait: dict[str, list[str]]) -> str:
    """One sentence, '' when nothing waits for the disk."""
    parts = []
    if wait.get("proxies"):
        days = wait["proxies"]
        shown = ", ".join(days[:SHOWN_DAYS]) + (" …" if len(days) > SHOWN_DAYS else "")
        parts.append(f"{len(days)} journée(s) dont les proxys attendent le disque, donc bloquées entièrement ({shown})")
    if wait.get("faits"):
        parts.append(f"{len(wait['faits'])} fiche(s) de faits")
    return " ; ".join(parts)


def remind(wait: dict[str, list[str]], notify) -> int:
    """Evening reminder: notify only when the disk is missing and something waits for it. Exit 1 then."""
    text = summary(wait)
    if not text:
        logger.info(f"{disk_text()} ; rien n'attend le disque")
        return 0
    logger.info(f"{disk_text()} ; attendent le disque : {text}")
    notify("Branche le disque des rushs avant la nuit", f"{disk_text()}. L'usine de 1 h 15 l'attend pour : {text}",
           None, failed=True)
    return 1


def install_reminder(log: Path) -> None:
    AGENT.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.tastecut.night-reminder</string>
  <key>ProgramArguments</key><array><string>{sys.executable}</string><string>-I</string><string>{SCRIPT}</string><string>rappel</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>{REMINDER_HOUR}</integer><key>Minute</key><integer>{REMINDER_MINUTE}</integer></dict>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string></dict>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict></plist>
""", encoding="utf-8")
    subprocess.run(["launchctl", "unload", str(AGENT)], capture_output=True, check=False)
    subprocess.run(["launchctl", "load", str(AGENT)], check=True)
    logger.info(f"rappel installé : {AGENT}, chaque soir à {REMINDER_HOUR} h {REMINDER_MINUTE}")
