"""Notifications of the heavy steps of tools/heavy.py (13 December 2026, the creator: an icon to glance at, a notification
to know; reworked the same day: with eight montages in parallel, one notification per step was 25 in 90 minutes).

Three kinds, each worth a notification:
- a failure, at once, with the low sound; a click opens the step's log (or the montage folder);
- a step longer than LONG_STEP_S (an indexation, a transcription: the one worth coming back for), at once;
- a summary « Tout est fini · N étapes en X min », sent once the encodage and leger lanes have been free for IDLE_S:
  successes of at least NOTIFY_MIN_S only, grouped. It is sent by the menu bar plugin (tools/barre_menus.py calls
  digest_if_idle every 10 s), so no process has to wait for the others to end.
Delivery: through SwiftBar (swiftbar://notify, so a click can do something) once macOS lists it as a notification
sender, else osascript (no click action);
the sound is played apart (Glass, Basso), so macOS Focus does not mute it: it is skipped while a quiet Focus is on
(14 December 2026, the creator: « faudrait les enlever quand le Mac rentre dans le mode nuit », the Sleep Focus the creator turns on
from their iPhone at bedtime, synced to the Mac). The notification itself is still sent: Focus already keeps it silent
in the Notification Centre, to read in the morning. ATELIER_NO_NOTIFY=1 silences everything (tests, batches).
State: review/heavy-notify-etat.json (end of the last step already summed up). Never raises: a missed notification
must not break a render.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import plistlib
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

from barre_menus_infos import ROOT, entry_end, montage_name, step_name
from heavy_queue import tickets

NOTIFY_MIN_S = 20          # a shorter success is not worth a summary line
LONG_STEP_S = 10 * 60      # a longer step is notified on its own, at once
IDLE_S = 60                # lanes free for this long: the work is really over
DIGEST_LANES = ("encodage", "leger")   # the lanes the editing waits on; a long indexation does not hold the summary
MAX_NAMES = 3
DISABLE_ENV = "ATELIER_NO_NOTIFY"
SOUND_OK = "/System/Library/Sounds/Glass.aiff"
SOUND_FAIL = "/System/Library/Sounds/Basso.aiff"
SWIFTBAR_PLUGIN = "file-attente.10s.sh"
SWIFTBAR_BUNDLE = "com.ameba.SwiftBar"
STATE = ROOT / "review/heavy-notify-etat.json"
JOBS_DIR = ROOT / "review/file-attente"
SECONDS_PER_MIN = 60
FOCUS_ASSERTIONS = Path.home() / "Library/DoNotDisturb/DB/Assertions.json"
QUIET_FOCUS = ("com.apple.sleep.sleep-mode", "com.apple.donotdisturb.mode.default")   # Repos, Ne pas déranger
APPLE_EPOCH = 978307200    # Focus dates count seconds from 1 January 2001

logger = logging.getLogger("heavy_notify")


def human_duration(seconds: float) -> str:
    if seconds < SECONDS_PER_MIN:
        return f"{seconds:.0f} s"
    minutes, rest = divmod(round(seconds), SECONDS_PER_MIN)
    return f"{minutes} min {rest:02d}"


def applescript_text(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def file_url(path: str) -> str:
    return "file://" + quote(path)


def swiftbar_can_notify() -> bool:
    """SwiftBar runs and macOS knows it as a notification sender (it is listed in the notification settings)."""
    if subprocess.run(["pgrep", "-x", "SwiftBar"], capture_output=True, check=False).returncode != 0:
        return False
    prefs = subprocess.run(["defaults", "export", "com.apple.ncprefs", "-"], capture_output=True, check=False).stdout
    try:
        return any(app.get("bundle-id") == SWIFTBAR_BUNDLE for app in plistlib.loads(prefs).get("apps", []))
    except (ValueError, plistlib.InvalidFileException):
        return False


def detached(cmd: list[str]) -> None:
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def quiet_focus(now: float | None = None, path: Path = FOCUS_ASSERTIONS) -> str | None:
    """Identifier of the quiet Focus on now (Sleep, Do Not Disturb), whichever device turned it on; None otherwise."""
    now = now or time.time()
    try:
        records = json.loads(path.read_text(encoding="utf-8"))["data"][0].get("storeAssertionRecords", [])
    except (OSError, ValueError, KeyError, IndexError):
        return None
    for record in records:
        details = record.get("assertionDetails", {})
        end = details.get("assertionDetailsUserVisibleEndDate")
        if details.get("assertionDetailsModeIdentifier") in QUIET_FOCUS and (end is None or end + APPLE_EPOCH > now):
            return details["assertionDetailsModeIdentifier"]
    return None


def send(title: str, body: str, href: str | None = None, failed: bool = False) -> None:
    """Show a notification and play its sound; a click follows `href` when SwiftBar delivers it."""
    if os.environ.get(DISABLE_ENV):
        return
    try:
        if swiftbar_can_notify():
            query = f"plugin={SWIFTBAR_PLUGIN}&title={quote(title)}&body={quote(body)}&silent=true"
            detached(["open", "-g", f"swiftbar://notify?{query}" + (f"&href={quote(href, safe='')}" if href else "")])
        else:
            detached(["osascript", "-e", f"display notification {applescript_text(body)} with title {applescript_text(title)}"])
        if not quiet_focus():
            detached(["afplay", SOUND_FAIL if failed else SOUND_OK])
    except OSError:
        logger.warning("notification impossible", exc_info=True)


def job_log(entry: dict) -> str | None:
    """Log of the newest file_attente.py job that ran this command, if the step was sent that way."""
    key = entry.get("cle")
    found = []
    for path in JOBS_DIR.glob("*.json") if key and JOBS_DIR.is_dir() else []:
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if job.get("cle") == key and job.get("log"):
            found.append((job.get("ajoute_ts", 0), job["log"]))
    return max(found)[1] if found else None


def notify_end(entry: dict) -> None:
    """Called at the end of each measured step (a journal line); only a failure or a very long step is notified."""
    code = entry.get("code")
    failed = code not in (0, None)
    if os.environ.get(DISABLE_ENV) or not (failed or entry.get("duree_s", 0) >= LONG_STEP_S):
        return
    lane = entry.get("voie", "?")
    following = tickets(lane)
    body = f"{human_duration(entry.get('duree_s', 0))} · file {lane}"
    body += f" · code {code}" if failed else ""
    body += f" · suivant : {step_name(following[0][1]['label'], following[0][1].get('cwd'))}" if following else ""
    where = job_log(entry) or entry.get("cwd")
    send(("Échec : " if failed else "Fini : ") + step_name(entry.get("label", "?"), entry.get("cwd")), body,
         file_url(where) if where else None, failed)


def read_state() -> float | None:
    try:
        return float(json.loads(STATE.read_text(encoding="utf-8"))["notifie_jusqua"])
    except (OSError, ValueError, KeyError):
        return None


def digest_batch(entries: list[dict], since: float) -> list[dict]:
    """Successful steps ended after `since`, long enough for a summary, short enough not to have had their own."""
    return [e for e in entries if e.get("code") in (0, None) and NOTIFY_MIN_S <= e.get("duree_s", 0) < LONG_STEP_S
            and entry_end(e) > since]


def digest_text(batch: list[dict]) -> tuple[str, str]:
    """Title « Tout est fini · 6 étapes en 42 min » and a body with the kinds and the montages."""
    start = min(entry_end(e) - e["duree_s"] - e.get("attente_s", 0) for e in batch)
    span = max(entry_end(e) for e in batch) - start
    kinds: dict[str, int] = {}
    for e in batch:
        kinds[e.get("type", "?")] = kinds.get(e.get("type", "?"), 0) + 1
    names = list(dict.fromkeys(m for e in batch if (m := montage_name(e.get("cwd")))))
    shown = ", ".join(names[:MAX_NAMES]) + (f" +{len(names) - MAX_NAMES}" if len(names) > MAX_NAMES else "")
    title = f"Tout est fini · {len(batch)} étape{'s' if len(batch) > 1 else ''} en {human_duration(span)}"
    return title, " · ".join(part for part in (", ".join(f"{k} ×{n}" for k, n in kinds.items()), shown) if part)


def digest_if_idle(entries: list[dict], busy: bool, now: float | None = None) -> bool:
    """Send the summary when the lanes are free (`busy` False) since IDLE_S; True when one was sent. Never raises."""
    now = now or time.time()
    try:
        if os.environ.get(DISABLE_ENV) or busy or not entries:
            return False
        if now - max(entry_end(e) for e in entries) < IDLE_S:
            return False
        STATE.parent.mkdir(parents=True, exist_ok=True)
        with STATE.open("a+", encoding="utf-8") as handle:       # one plugin run at a time decides
            fcntl.flock(handle, fcntl.LOCK_EX)
            since = read_state()
            if since is None:                                      # first run: what ended before is already known
                since = now
            batch = digest_batch(entries, since)
            handle.seek(0)
            handle.truncate()
            handle.write(json.dumps({"notifie_jusqua": max(entry_end(e) for e in entries)}))
        if batch:
            send(*digest_text(batch))
        return bool(batch)
    except Exception:  # noqa: BLE001 - the icon must keep drawing whatever happens here
        logger.exception("résumé de fin d'étapes impossible")
        return False
