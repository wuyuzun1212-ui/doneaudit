#!/bin/bash
# Build DoneAudit.app (macOS). Usage: ./macos/build-app.sh [output-dir]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/dist}"
APP="$OUT/DoneAudit.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/doneaudit-pkg"
cp -R "$ROOT/doneaudit" "$APP/Contents/Resources/doneaudit-pkg/doneaudit"
find "$APP/Contents/Resources" -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>DoneAudit</string>
  <key>CFBundleDisplayName</key><string>DoneAudit</string>
  <key>CFBundleIdentifier</key><string>app.doneaudit.mac</string>
  <key>CFBundleVersion</key><string>0.2.0</string>
  <key>CFBundleShortVersionString</key><string>0.2.0</string>
  <key>CFBundleExecutable</key><string>DoneAudit</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
swiftc -O -parse-as-library -o "$APP/Contents/MacOS/DoneAudit" \
  "$ROOT/macos/DoneAuditApp.swift" \
  -framework SwiftUI -framework AppKit -framework UserNotifications
codesign --force --deep --sign - "$APP" 2>/dev/null || true
echo "Built: $APP"
