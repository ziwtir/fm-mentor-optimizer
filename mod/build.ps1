# Builds the in-game mod and its engine, and installs both into FM27's BepInEx\plugins folder.
# Usage (from anywhere):
#   powershell -ExecutionPolicy Bypass -File C:\dev\fm-mentor-opt\mod\build.ps1
#   ... -FMDir "D:\Games\Football Manager 27"   (FM27 installed somewhere else)
#   ... -SkipEngine                              (only rebuild the mod, keep the installed engine)
param(
    [string]$FMDir = "C:\Program Files (x86)\Steam\steamapps\common\Football Manager 27",
    [switch]$SkipEngine
)

$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent

if (-not (Test-Path "$FMDir\BepInEx\interop")) {
    Write-Host "Can't find BepInEx\interop in: $FMDir" -ForegroundColor Red
    Write-Host "Pass your FM27 folder with -FMDir, and make sure FM27 has been started once with BepInEx installed."
    exit 1
}
if (Get-Process -Name "fm" -ErrorAction SilentlyContinue) {
    Write-Host "Close Football Manager 27 first (it locks the plugin file)." -ForegroundColor Yellow
    exit 1
}

# 1. The mod (C#)
Write-Host "Building the mod..." -ForegroundColor Cyan
dotnet build (Join-Path $PSScriptRoot "FMMentoringMod.csproj") -c Release "-p:FMDir=$FMDir" -nologo -v:minimal
if ($LASTEXITCODE -ne 0) {
    Write-Host "Mod build failed - send the red error lines above." -ForegroundColor Red
    exit 1
}

# 2. The engine (the optimizer, packaged without a window)
if (-not $SkipEngine) {
    Write-Host "Building the engine (takes a minute)..." -ForegroundColor Cyan
    Push-Location $repo
    try {
        uv sync
        uv run --with pyinstaller pyinstaller --noconfirm --clean --onedir --console --noupx `
            --name fm-mentor-engine --paths "$repo\src" --collect-all fmsave `
            --exclude-module webview --exclude-module clr `
            --distpath "$repo\build\engine-dist" --workpath "$repo\build\engine-work" `
            "$repo\scripts\engine.py"
        if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
    } catch {
        Write-Host "Engine build failed - send the red error lines above." -ForegroundColor Red
        exit 1
    } finally {
        Pop-Location
    }
}

# 3. Install
$dest = Join-Path $FMDir "BepInEx\plugins\FMMentoringOptimizer"
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item (Join-Path $PSScriptRoot "bin\FMMentoringOptimizer.Mod.dll") $dest -Force
$engine = "$repo\build\engine-dist\fm-mentor-engine"
if (Test-Path $engine) {
    if (Test-Path "$dest\engine") { Remove-Item -Recurse -Force "$dest\engine" }
    Copy-Item -Recurse $engine "$dest\engine"
} elseif (-not (Test-Path "$dest\engine\fm-mentor-engine.exe")) {
    Write-Host "Warning: no engine installed. Run this again without -SkipEngine." -ForegroundColor Yellow
}
Write-Host "Installed to $dest" -ForegroundColor Green
