#!/bin/bash
# Build OpenTab for Linux: a .tar.gz with the program, its icon and a menu
# entry, plus an AppImage when appimagetool is installed.
#
#   ./Create_Binaries/build_linux.sh
#
# Output: Create_Binaries/output/linux/
# Needs:  Rust (https://rustup.rs) and the usual GUI build packages, e.g.
#   Debian/Ubuntu: sudo apt install build-essential pkg-config libxkbcommon-dev \
#                    libgtk-3-dev libwayland-dev libxcb1-dev libgl1-mesa-dev
#   Fedora:        sudo dnf install gcc pkgconf-pkg-config libxkbcommon-devel \
#                    gtk3-devel wayland-devel libxcb-devel mesa-libGL-devel
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
VERSION="$(sed -n 's/^version *= *"\(.*\)"/\1/p' Cargo.toml | head -1)"
ARCH="$(uname -m)"
OUT="$ROOT/Create_Binaries/output/linux"
NAME="OpenTab-$VERSION-linux-$ARCH"
PKG="$OUT/$NAME"

command -v cargo >/dev/null || { echo "Rust is not installed. Get it from https://rustup.rs"; exit 1; }

echo "==> Building OpenTab $VERSION (release)"
cargo build --release
BIN=target/release/opentab

echo "==> Assembling $NAME"
rm -rf "$PKG"
mkdir -p "$PKG"
cp "$BIN" "$PKG/opentab"
for s in 16 32 48 64 128 256 512; do
  mkdir -p "$PKG/icons/hicolor/${s}x${s}/apps"
  "$BIN" --export-icon "$PKG/icons/hicolor/${s}x${s}/apps/opentab.png" $s >/dev/null
done
cp "$PKG/icons/hicolor/256x256/apps/opentab.png" "$PKG/opentab.png"

cat > "$PKG/opentab.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=OpenTab
GenericName=Statistical Workbench
Comment=Open-source Minitab-style statistics, SPC and graphs
Exec=opentab %F
Icon=opentab
Terminal=false
Categories=Office;Science;Math;Education;
Keywords=statistics;spc;minitab;regression;anova;
StartupWMClass=opentab
DESKTOP

cat > "$PKG/install.sh" <<'INSTALL'
#!/bin/bash
# Install OpenTab for the current user (no sudo): program in ~/.local/bin,
# icon and menu entry in ~/.local/share.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin"; SHARE="$HOME/.local/share"
mkdir -p "$BIN" "$SHARE/applications"
install -m 755 "$HERE/opentab" "$BIN/opentab"
cp -r "$HERE/icons" "$SHARE/"
sed "s|^Exec=opentab|Exec=$BIN/opentab|" "$HERE/opentab.desktop" > "$SHARE/applications/opentab.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$SHARE/applications" || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q "$SHARE/icons/hicolor" || true
echo "OpenTab installed. Find it in your applications menu, or run: $BIN/opentab"
INSTALL

cat > "$PKG/uninstall.sh" <<'UNINSTALL'
#!/bin/bash
# Remove what install.sh put in your home folder.
rm -f "$HOME/.local/bin/opentab" "$HOME/.local/share/applications/opentab.desktop"
find "$HOME/.local/share/icons/hicolor" -name opentab.png -delete 2>/dev/null || true
echo "OpenTab removed."
UNINSTALL
chmod +x "$PKG/opentab" "$PKG/install.sh" "$PKG/uninstall.sh"

echo "==> Creating $NAME.tar.gz"
tar -C "$OUT" -czf "$OUT/$NAME.tar.gz" "$NAME"

# Optional single-file AppImage (https://github.com/AppImage/appimagetool).
APPIMAGETOOL="$(command -v appimagetool || command -v appimagetool-x86_64.AppImage || true)"
if [[ -n "$APPIMAGETOOL" ]]; then
  echo "==> Creating AppImage"
  APPDIR="$OUT/.OpenTab.AppDir"
  rm -rf "$APPDIR"
  mkdir -p "$APPDIR/usr/bin"
  cp "$PKG/opentab" "$APPDIR/usr/bin/"
  mkdir -p "$APPDIR/usr/share"
  cp -r "$PKG/icons" "$APPDIR/usr/share/"
  cp "$PKG/opentab.desktop" "$PKG/opentab.png" "$APPDIR/"
  ln -s opentab.png "$APPDIR/.DirIcon"
  printf '#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/usr/bin/opentab" "$@"\n' > "$APPDIR/AppRun"
  chmod +x "$APPDIR/AppRun"
  ARCH="$ARCH" "$APPIMAGETOOL" "$APPDIR" "$OUT/$NAME.AppImage"
  rm -rf "$APPDIR"
else
  echo "(appimagetool not found: skipping the AppImage; the .tar.gz is complete)"
fi

echo
echo "Done:"
echo "  $PKG/            (run ./opentab, or ./install.sh to add it to your menu)"
echo "  $OUT/$NAME.tar.gz"
[[ -n "$APPIMAGETOOL" ]] && echo "  $OUT/$NAME.AppImage"
exit 0
