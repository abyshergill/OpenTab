#!/bin/bash
# Build OpenTab for macOS: OpenTab.app (with icon) and a .dmg installer.
#
#   ./Create_Binaries/build_macos.sh              # app for this Mac's CPU
#   ./Create_Binaries/build_macos.sh --universal  # one app for Apple Silicon + Intel
#
# Output: Create_Binaries/output/macos/
# Needs:  Rust (https://rustup.rs) and the Xcode command-line tools
#         (xcode-select --install). Nothing else.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
VERSION="$(sed -n 's/^version *= *"\(.*\)"/\1/p' Cargo.toml | head -1)"
OUT="$ROOT/Create_Binaries/output/macos"
APP="$OUT/OpenTab.app"
WORK="$OUT/.work"

UNIVERSAL=0
[[ "${1:-}" == "--universal" ]] && UNIVERSAL=1

command -v cargo >/dev/null || { echo "Rust is not installed. Get it from https://rustup.rs"; exit 1; }
command -v iconutil >/dev/null || { echo "Install the Xcode command-line tools: xcode-select --install"; exit 1; }

echo "==> Building OpenTab $VERSION (release)"
if [[ $UNIVERSAL == 1 ]]; then
  rustup target add aarch64-apple-darwin x86_64-apple-darwin
  cargo build --release --target aarch64-apple-darwin
  cargo build --release --target x86_64-apple-darwin
  mkdir -p target/universal
  lipo -create -output target/universal/opentab \
    target/aarch64-apple-darwin/release/opentab \
    target/x86_64-apple-darwin/release/opentab
  BIN=target/universal/opentab
  ARCH=universal
else
  cargo build --release
  BIN=target/release/opentab
  ARCH="$(uname -m)"
fi

echo "==> Creating the app icon"
rm -rf "$APP" "$WORK"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$WORK/OpenTab.iconset"
for s in 16 32 128 256 512; do
  "$BIN" --export-icon "$WORK/OpenTab.iconset/icon_${s}x${s}.png" $s >/dev/null
  "$BIN" --export-icon "$WORK/OpenTab.iconset/icon_${s}x${s}@2x.png" $((s * 2)) >/dev/null
done
iconutil -c icns "$WORK/OpenTab.iconset" -o "$APP/Contents/Resources/OpenTab.icns"

echo "==> Assembling OpenTab.app"
cp "$BIN" "$APP/Contents/MacOS/OpenTab"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>OpenTab</string>
  <key>CFBundleDisplayName</key><string>OpenTab</string>
  <key>CFBundleIdentifier</key><string>io.github.abyshergill.opentab</string>
  <key>CFBundleExecutable</key><string>OpenTab</string>
  <key>CFBundleIconFile</key><string>OpenTab</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSHumanReadableCopyright</key><string>github.com/abyshergill/OpenTab</string>
</dict></plist>
PLIST

# Ad-hoc signature: Apple Silicon refuses to run unsigned apps. This is not a
# Developer ID signature, so a downloaded copy still needs right-click > Open
# the first time (see Create_Binaries/README.md).
codesign --force --deep --sign - "$APP"

echo "==> Creating the .dmg"
DMG="$OUT/OpenTab-$VERSION-macos-$ARCH.dmg"
mkdir -p "$WORK/dmg"
cp -R "$APP" "$WORK/dmg/"
ln -s /Applications "$WORK/dmg/Applications"
rm -f "$DMG"
hdiutil create -quiet -volname "OpenTab $VERSION" -srcfolder "$WORK/dmg" -ov -format UDZO "$DMG"
rm -rf "$WORK"

echo
echo "Done:"
echo "  $APP"
echo "  $DMG"
