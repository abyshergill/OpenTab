# Build OpenTab for Windows: OpenTab.exe with its icon built in, and a .zip.
#
#   powershell -ExecutionPolicy Bypass -File Create_Binaries\build_windows.ps1
#   powershell -ExecutionPolicy Bypass -File Create_Binaries\build_windows.ps1 -Install
#
# -Install also copies OpenTab to %LOCALAPPDATA%\Programs\OpenTab and adds
# Start Menu and Desktop shortcuts.
#
# Output: Create_Binaries\output\windows\
# Needs:  Rust (https://rustup.rs) with the default MSVC toolchain, and the
#         Visual Studio Build Tools "Desktop development with C++" workload
#         (rustup offers to install it). Its rc.exe embeds the icon.
param([switch]$Install)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Version = (Select-String -Path Cargo.toml -Pattern '^version\s*=\s*"(.*)"' | Select-Object -First 1).Matches[0].Groups[1].Value
$Arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x64" }
$Out = Join-Path $Root "Create_Binaries\output\windows"
$Name = "OpenTab-$Version-windows-$Arch"
$Pkg = Join-Path $Out $Name

if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
    Write-Host "Rust is not installed. Get it from https://rustup.rs" -ForegroundColor Red
    exit 1
}

Write-Host "==> Building OpenTab $Version (release)"
cargo build --release
if ($LASTEXITCODE -ne 0) { Write-Host "Build failed." -ForegroundColor Red; exit 1 }

Write-Host "==> Assembling $Name"
if (Test-Path $Pkg) { Remove-Item -Recurse -Force $Pkg }
New-Item -ItemType Directory -Force -Path $Pkg | Out-Null
Copy-Item "target\release\opentab.exe" (Join-Path $Pkg "OpenTab.exe")
Copy-Item "assets\icon.ico" (Join-Path $Pkg "OpenTab.ico")
@"
OpenTab $Version for Windows
============================

Double-click OpenTab.exe to start. No installation is needed.

Windows SmartScreen may warn that the app is from an unknown publisher,
because it is not code-signed. Click "More info", then "Run anyway".

Help, binaries and source: https://github.com/abyshergill/OpenTab
"@ | Set-Content -Encoding UTF8 (Join-Path $Pkg "README.txt")

Write-Host "==> Creating $Name.zip"
$Zip = Join-Path $Out "$Name.zip"
if (Test-Path $Zip) { Remove-Item -Force $Zip }
Compress-Archive -Path $Pkg -DestinationPath $Zip

if ($Install) {
    Write-Host "==> Installing for the current user"
    $Dest = Join-Path $env:LOCALAPPDATA "Programs\OpenTab"
    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    Copy-Item (Join-Path $Pkg "*") $Dest -Recurse -Force
    $Shell = New-Object -ComObject WScript.Shell
    $Places = @(
        (Join-Path ([Environment]::GetFolderPath("Programs")) "OpenTab.lnk"),
        (Join-Path ([Environment]::GetFolderPath("Desktop")) "OpenTab.lnk")
    )
    foreach ($Lnk in $Places) {
        $S = $Shell.CreateShortcut($Lnk)
        $S.TargetPath = Join-Path $Dest "OpenTab.exe"
        $S.WorkingDirectory = $Dest
        $S.IconLocation = (Join-Path $Dest "OpenTab.exe") + ",0"
        $S.Description = "OpenTab statistical workbench"
        $S.Save()
    }
    Write-Host "Installed to $Dest, with Start Menu and Desktop shortcuts."
}

Write-Host ""
Write-Host "Done:"
Write-Host "  $Pkg\OpenTab.exe"
Write-Host "  $Zip"
