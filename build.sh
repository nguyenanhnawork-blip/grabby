#!/bin/bash
# Build Grabby.app into dist/.   Usage: ./build.sh [--install]
#   --install   also copy the app to /Applications
set -euo pipefail
cd "$(dirname "$0")"

APP="dist/Grabby.app"
BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT

echo "→ Compiling (arm64 + x86_64)…"
for arch in arm64 x86_64; do
  swiftc -O -target "$arch-apple-macos12.0" -framework Cocoa -framework WebKit \
         macos/main.swift -o "$BUILD/Grabby-$arch"
done

echo "→ Assembling $APP…"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/server"
lipo -create "$BUILD/Grabby-arm64" "$BUILD/Grabby-x86_64" -output "$APP/Contents/MacOS/Grabby"
cp macos/Info.plist "$APP/Contents/Info.plist"
cp assets/Grabby.icns "$APP/Contents/Resources/Grabby.icns"
cp server/app.py server/index.html "$APP/Contents/Resources/server/"

echo "→ Signing (ad-hoc)…"
codesign --force --deep --sign - "$APP"

if [[ "${1:-}" == "--install" ]]; then
  echo "→ Installing to /Applications…"
  osascript -e 'tell application "Grabby" to quit' >/dev/null 2>&1 || true
  rm -rf /Applications/Grabby.app
  cp -R "$APP" /Applications/
  echo "✓ Installed /Applications/Grabby.app"
else
  echo "✓ Built $APP"
fi

command -v yt-dlp >/dev/null || [[ -x /opt/homebrew/bin/yt-dlp ]] || echo "! yt-dlp not found — run: brew install yt-dlp"
command -v ffmpeg >/dev/null || [[ -x /opt/homebrew/bin/ffmpeg ]] || echo "! ffmpeg not found — run: brew install ffmpeg"
