"""launchd agent of the night factory (usine_nuit.py installer): runs `usine_nuit.py nuit` each night at NIGHT_HOUR h 15."""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger("usine_nuit")

AGENT = Path.home() / "Library/LaunchAgents/com.tastecut.night-factory.plist"
SCRIPT = Path(__file__).resolve().parent / "usine_nuit.py"


def install(log: Path, night_hour: int) -> None:
    AGENT.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.tastecut.night-factory</string>
  <key>ProgramArguments</key><array><string>{sys.executable}</string><string>-I</string><string>{SCRIPT}</string><string>nuit</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>{night_hour}</integer><key>Minute</key><integer>15</integer></dict>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string></dict>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict></plist>
""", encoding="utf-8")
    subprocess.run(["launchctl", "unload", str(AGENT)], capture_output=True, check=False)
    subprocess.run(["launchctl", "load", str(AGENT)], check=True)
    logger.info(f"installée : {AGENT}, chaque nuit à {night_hour} h 15")
