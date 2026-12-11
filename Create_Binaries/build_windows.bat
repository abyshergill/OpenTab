@echo off
rem Double-click this file (or run it from cmd) to build OpenTab for Windows.
rem Add  -Install  to also install it with Start Menu and Desktop shortcuts:
rem     Create_Binaries\build_windows.bat -Install
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
if errorlevel 1 (echo. & echo Build failed. & pause & exit /b 1)
echo.
pause
