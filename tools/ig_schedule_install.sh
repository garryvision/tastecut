#!/bin/zsh
# Active le relevé quotidien des statistiques Instagram sur ce Mac, à 9 h, ou à la sortie de veille si le Mac dormait.
# Tourne en local : aucun appel à Claude, aucun quota consommé.
# Pour l'arrêter : launchctl bootout gui/$(id -u)/com.tastecut.instagram-stats
#                  puis supprimer ~/Library/LaunchAgents/com.tastecut.instagram-stats.plist
# Plusieurs comptes : TASTECUT_COMPTE=<compte> nomme la tâche com.tastecut.instagram-stats.<compte> (une tâche par compte).
# IG_SCHEDULE_DRY_RUN=1 affiche la tâche sans l'installer.

set -eu

readonly LABEL="com.tastecut.instagram-stats${TASTECUT_COMPTE:+.$TASTECUT_COMPTE}"
readonly SCRIPT="${0:A:h}/ig_stats.py"
readonly PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

if [[ -z "${TASTECUT_IG_USER_ID:-}" ]]; then
  print "Set TASTECUT_IG_USER_ID first: docs/how-to/publish-to-instagram.md" >&2
  exit 1
fi
readonly LOG="$HOME/Library/Logs/ig-stats${TASTECUT_COMPTE:+-$TASTECUT_COMPTE}.log"

plist() {
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>-I</string>
    <string>$SCRIPT</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>0</integer></dict>
  <key>EnvironmentVariables</key>
  <dict>
    <key>TASTECUT_IG_USER_ID</key><string>$TASTECUT_IG_USER_ID</string>
    <key>TASTECUT_STATS_WORKER_URL</key><string>${TASTECUT_STATS_WORKER_URL:-}</string>
    <key>TASTECUT_KEYCHAIN_ACCOUNT</key><string>${TASTECUT_KEYCHAIN_ACCOUNT:-tastecut}</string>
    <key>TASTECUT_TZ</key><string>${TASTECUT_TZ:-Europe/Paris}</string>
    <key>TASTECUT_COMPTE</key><string>${TASTECUT_COMPTE:-}</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>ProcessType</key><string>Background</string>
  <key>Nice</key><integer>15</integer>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF
}

if [[ -n "${IG_SCHEDULE_DRY_RUN:-}" ]]; then
  plist
  exit 0
fi
plist > "$PLIST"

plutil -lint "$PLIST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
launchctl print "gui/$(id -u)/$LABEL" >/dev/null
print "✅ Relevé quotidien activé : tous les jours à 9 h."
