#!/bin/zsh
# Build OpenTab.app (macOS) with an icon generated from assets/icon.svg.
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --release
APP=dist/OpenTab.app
rm -rf "$APP" dist/OpenTab.iconset
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" dist/OpenTab.iconset

# Rasterise the SVG icon (the app itself does this with resvg) and build an .icns
./target/release/opentab --export-icon dist/icon_1024.png
for s in 16 32 64 128 256 512; do
  sips -z $s $s dist/icon_1024.png --out dist/OpenTab.iconset/icon_${s}x${s}.png >/dev/null
  d=$((s*2)); sips -z $d $d dist/icon_1024.png --out dist/OpenTab.iconset/icon_${s}x${s}@2x.png >/dev/null
done
iconutil -c icns dist/OpenTab.iconset -o "$APP/Contents/Resources/OpenTab.icns"
cp dist/icon_1024.png assets/icon.png
rm -rf dist/OpenTab.iconset

cp target/release/opentab "$APP/Contents/MacOS/OpenTab"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>OpenTab</string>
  <key>CFBundleDisplayName</key><string>OpenTab</string>
  <key>CFBundleIdentifier</key><string>org.opentab.app</string>
  <key>CFBundleExecutable</key><string>OpenTab</string>
  <key>CFBundleIconFile</key><string>OpenTab</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
echo "Built $APP"
