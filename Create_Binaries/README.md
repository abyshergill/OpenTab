# Create_Binaries

Scripts that build ready-to-use OpenTab binaries, with the OpenTab icon, for
macOS, Windows and Linux. Each script must run on the system it builds for:
build the Windows binary on Windows, and so on.

Everything is written to `Create_Binaries/output/` (not committed to git).

## First, install Rust

All three systems need Rust: https://rustup.rs

| System  | Also needs |
|---------|------------|
| macOS   | Xcode command-line tools: `xcode-select --install` |
| Windows | Visual Studio Build Tools with **Desktop development with C++** (the Rust installer offers to add it) |
| Linux   | GUI build packages. Debian/Ubuntu: `sudo apt install build-essential pkg-config libxkbcommon-dev libwayland-dev libxcb1-dev libgl1-mesa-dev` |

## macOS

```bash
./Create_Binaries/build_macos.sh              # for this Mac's processor
./Create_Binaries/build_macos.sh --universal  # one app for Apple Silicon and Intel Macs
```

You get `output/macos/OpenTab.app` and `output/macos/OpenTab-<version>-macos-<arch>.dmg`.
Open the `.dmg` and drag OpenTab into Applications.

The app is signed ad hoc, not with an Apple Developer ID. On another Mac,
the first launch is blocked: right-click OpenTab → **Open** → **Open**, or run
`xattr -dr com.apple.quarantine /Applications/OpenTab.app`.

## Windows

Double-click `Create_Binaries\build_windows.bat`, or in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File Create_Binaries\build_windows.ps1
powershell -ExecutionPolicy Bypass -File Create_Binaries\build_windows.ps1 -Install
```

You get `output\windows\OpenTab-<version>-windows-x64\OpenTab.exe` (the icon is
built into the .exe, and no console window opens) and a `.zip` of that folder
to share. `-Install` also copies it to `%LOCALAPPDATA%\Programs\OpenTab` and
adds Start Menu and Desktop shortcuts.

The .exe is not code-signed, so SmartScreen may warn on first run: click
**More info** → **Run anyway**.

## Linux

```bash
./Create_Binaries/build_linux.sh
```

You get `output/linux/OpenTab-<version>-linux-<arch>/` and a `.tar.gz` of it.
Inside: `opentab` (run it directly), the icon in all sizes, a menu entry, and
`install.sh` / `uninstall.sh`, which add or remove OpenTab in your
applications menu for the current user (no sudo). If
[appimagetool](https://github.com/AppImage/appimagetool) is on your PATH, a
single-file `.AppImage` is made as well.

Build on the oldest distribution you want to support: a binary built on a new
distribution may not start on an older one.

## Where the icon comes from

`assets/icon.svg` is the only source. The program draws it at any size
(`opentab --export-icon file.png 256`), and the scripts use that to make the
macOS `.icns` and the Linux icons. On Windows, `build.rs` embeds
`assets/icon.ico` into the .exe. If you change `icon.svg`, regenerate
`icon.ico` from it too.

## Help

Can't build it yourself? Contact [@abyshergill on GitHub](https://github.com/abyshergill)
or [open an issue](https://github.com/abyshergill/OpenTab/issues).

## Automatic releases on GitHub

`.github/workflows/release.yml` runs these same scripts on GitHub's macOS,
Windows and Linux machines. Push a version tag and the `.dmg`, `.zip` and
`.tar.gz` are attached to a new release:

```bash
git tag v0.1.1 && git push origin v0.1.1
```

Remember to raise `version` in `Cargo.toml` first.
