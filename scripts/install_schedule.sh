#!/usr/bin/env bash
# Register the weekly refresh as a macOS launchd agent so it runs every
# Sunday 6am and survives reboots. Re-run to reinstall.
set -euo pipefail
cd "$(dirname "$0")/.."
PROJ="$(pwd)"
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
LABEL="com.rimcountry.weekly"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>WorkingDirectory</key><string>$PROJ</string>
  <key>ProgramArguments</key>
  <array>
    <string>$UV</string>
    <string>run</string>
    <string>python</string>
    <string>-m</string>
    <string>src.scheduler.weekly</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$PROJ/logs/launchd.out.log</string>
  <key>StandardErrorPath</key><string>$PROJ/logs/launchd.err.log</string>
</dict>
</plist>
PLIST

launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Installed launchd agent: $LABEL"
echo "It keeps a scheduler alive; refresh runs Sunday 06:00 America/Phoenix."
echo "To stop:  launchctl unload \"$PLIST\""
