# Builds dist\FM-Mentor-Optimizer.exe: one file that opens the app in its own native window.
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

# Windows can't overwrite a program that's running, so close any open copy first.
Get-Process -Name "FM-Mentor-Optimizer" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500

uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed - see the messages above." }

uv run --with pyinstaller pyinstaller `
    --noconfirm --clean --onefile --windowed `
    --name "FM-Mentor-Optimizer" `
    --icon "assets/icon.ico" `
    --paths src `
    --collect-all fmsave `
    --collect-all webview `
    --hidden-import clr `
    --add-data "src/fm_mentor_opt/static;fm_mentor_opt/static" `
    --add-data "src/fm_mentor_opt/data;fm_mentor_opt/data" `
    scripts/launcher.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed - see the messages above." }

Write-Host ""
Write-Host "Done: dist\FM-Mentor-Optimizer.exe - double-click it to test."
