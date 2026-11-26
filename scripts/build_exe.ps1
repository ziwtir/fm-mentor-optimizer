# Builds dist\FM-Mentor-Optimizer-windows.zip: a folder with FM-Mentor-Optimizer.exe inside.
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
#
# Why a folder and not a single .exe: a one-file PyInstaller app unpacks itself into a temp
# folder at startup, which some antivirus heuristics mistake for malware. A plain folder
# avoids that (and starts faster). UPX compression is off for the same reason.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

# Windows can't overwrite a program that's running, so close any open copy first.
Get-Process -Name "FM-Mentor-Optimizer" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500

uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed - see the messages above." }

uv run --with pyinstaller pyinstaller `
    --noconfirm --clean --onedir --windowed --noupx `
    --name "FM-Mentor-Optimizer" `
    --icon "assets/icon.ico" `
    --version-file "scripts/version_info.txt" `
    --paths src `
    --collect-all fmsave `
    --collect-all webview `
    --hidden-import clr `
    --add-data "src/fm_mentor_opt/static;fm_mentor_opt/static" `
    --add-data "src/fm_mentor_opt/data;fm_mentor_opt/data" `
    scripts/launcher.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed - see the messages above." }

$zip = "dist\FM-Mentor-Optimizer-windows.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path "dist\FM-Mentor-Optimizer" -DestinationPath $zip

Write-Host ""
Write-Host "Done: dist\FM-Mentor-Optimizer\FM-Mentor-Optimizer.exe (double-click to test)"
Write-Host "      $zip (this is what you share)"
