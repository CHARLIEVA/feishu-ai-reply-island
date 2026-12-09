#!/bin/zsh
set -euo pipefail

ROOT_DIR="${0:A:h}"
APP_DIR="${1:-$ROOT_DIR/FeishuKnowledgeOverlay.app}"
VERSION="$(<"$ROOT_DIR/VERSION")"
ARCH="$(uname -m)"
MACOS_DIR="$APP_DIR/Contents/MacOS"
SRC="$ROOT_DIR/macos_app/FeishuKnowledgeOverlay.swift"

mkdir -p "$MACOS_DIR"

cat > "$APP_DIR/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>zh_CN</string>
  <key>CFBundleExecutable</key>
  <string>FeishuKnowledgeOverlay</string>
  <key>CFBundleIdentifier</key>
  <string>com.local.feishu-knowledge-island</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>相关知识助手</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>$VERSION</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
PLIST

echo "Compiling native macOS overlay app..."
swiftc \
  -O \
  -target "$ARCH-apple-macos13.0" \
  -framework AppKit \
  -framework WebKit \
  -framework Carbon \
  -framework CoreGraphics \
  "$SRC" \
  -o "$MACOS_DIR/FeishuKnowledgeOverlay"

echo "Built: $APP_DIR"
