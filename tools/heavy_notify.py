"""End-of-step notifications of tools/heavy.py (13 December 2026, the creator: an icon to glance at, a notification to know).

A macOS notification (osascript, nothing to install) when a heavy step ends after at least NOTIFY_MIN_S, and always
when it fails: title « Fini » or « Échec » with the label, then the duration, the lane and the step that starts next.
Soft sound on success, low sound on failure. ATELIER_NO_NOTIFY=1 silences them (tests, batches).
"""

from __future__ import annotations

import os
import subprocess

from heavy_queue import tickets

NOTIFY_MIN_S = 20
DISABLE_ENV = "ATELIER_NO_NOTIFY"
SOUND_OK = "Glass"
SOUND_FAIL = "Basso"
SECONDS_PER_MIN = 60


def human_duration(seconds: float) -> str:
    if seconds < SECONDS_PER_MIN:
        return f"{seconds:.0f} s"
    minutes, rest = divmod(round(seconds), SECONDS_PER_MIN)
    return f"{minutes} min {rest:02d}"


def applescript_text(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify_end(entry: dict) -> None:
    """Notify the end of a measured step (a journal line of heavy_journal.measure); never raises."""
    code = entry.get("code")
    failed = code not in (0, None)
    if os.environ.get(DISABLE_ENV) or (not failed and entry.get("duree_s", 0) < NOTIFY_MIN_S):
        return
    lane = entry.get("voie", "?")
    following = tickets(lane)
    body = f"{human_duration(entry.get('duree_s', 0))} · file {lane}"
    body += f" · code {code}" if failed else ""
    body += f" · suivant : {following[0][1]['label']}" if following else ""
    script = (f"display notification {applescript_text(body)} "
              f"with title {applescript_text(('Échec : ' if failed else 'Fini : ') + entry.get('label', '?'))} "
              f"sound name {applescript_text(SOUND_FAIL if failed else SOUND_OK)}")
    try:
        subprocess.Popen(["osascript", "-e", script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass  # a missed notification must never break a render
