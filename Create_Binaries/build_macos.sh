#!/bin/bash
# Build OpenTab for macOS: OpenTab.app (with icon) and a .dmg installer.
#
#   ./Create_Binaries/build_macos.sh              # app for this Mac's CPU
#   ./Create_Binaries/build_macos.sh --universal  # one app for Apple Silicon + Intel
#
# Output: Create_Binaries/output/macos/
# Needs:  Rust (https://rustup.rs) and the Xcode command-line tools
#         (xcode-select --install). Nothing else.
#
# Signing and notarization (removes the "Apple could not verify OpenTab"
# warning; needs an Apple Developer Program membership). Set these before
# running, otherwise the app is only signed ad hoc:
#   MACOS_SIGN_IDENTITY   "Developer ID Application: Your Name (TEAMID)"
#   and for notarization, either
#   APPLE_NOTARY_PROFILE  a profile saved with `xcrun notarytool store-credentials`
#   or APPLE_ID + APPLE_TEAM_ID + APPLE_APP_PASSWORD (an app-specific password)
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

SIGN_ID="${MACOS_SIGN_IDENTITY:-}"
if [[ -n "$SIGN_ID" ]]; then
  echo "==> Signing with $SIGN_ID (hardened runtime)"
  codesign --force --options runtime --timestamp --sign "$SIGN_ID" "$APP"
else
  # Ad-hoc signature: Apple Silicon refuses to run unsigned apps. A downloaded
  # copy still shows "Apple could not verify..." (see Create_Binaries/README.md).
  echo "==> Signing ad hoc (set MACOS_SIGN_IDENTITY for a Developer ID signature)"
  codesign --force --deep --sign - "$APP"
fi
codesign --verify --strict "$APP"

echo "==> Creating the .dmg"
DMG="$OUT/OpenTab-$VERSION-macos-$ARCH.dmg"
mkdir -p "$WORK/dmg"
cp -R "$APP" "$WORK/dmg/"
ln -s /Applications "$WORK/dmg/Applications"
rm -f "$DMG"
hdiutil create -quiet -volname "OpenTab $VERSION" -srcfolder "$WORK/dmg" -ov -format UDZO "$DMG"
rm -rf "$WORK"

if [[ -n "$SIGN_ID" ]]; then
  codesign --force --timestamp --sign "$SIGN_ID" "$DMG"
  NOTARY=()
  if [[ -n "${APPLE_NOTARY_PROFILE:-}" ]]; then
    NOTARY=(--keychain-profile "$APPLE_NOTARY_PROFILE")
  elif [[ -n "${APPLE_ID:-}" && -n "${APPLE_TEAM_ID:-}" && -n "${APPLE_APP_PASSWORD:-}" ]]; then
    NOTARY=(--apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" --password "$APPLE_APP_PASSWORD")
  fi
  if [[ ${#NOTARY[@]} -gt 0 ]]; then
    echo "==> Notarizing with Apple (usually a few minutes)"
    xcrun notarytool submit "$DMG" "${NOTARY[@]}" --wait
    xcrun stapler staple "$DMG"
    xcrun stapler staple "$APP" || echo "(could not staple the .app itself; the .dmg is stapled)"
    spctl --assess --type open --context context:primary-signature -v "$DMG"
  else
    echo "(signed but not notarized: set APPLE_NOTARY_PROFILE, or APPLE_ID + APPLE_TEAM_ID + APPLE_APP_PASSWORD)"
  fi
fi

echo
echo "Done:"
echo "  $APP"
echo "  $DMG"
