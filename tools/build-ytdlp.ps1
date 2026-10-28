# Build a standalone yt-dlp.exe from the locally installed yt_dlp package.
#
# Why: the official yt-dlp.exe is downloaded from GitHub, which is often
# unreachable here. PyInstaller can produce an equivalent single-file binary
# from the pip-installed module, fully offline.
#
# Output: release_bin\yt-dlp.exe  (picked up by scripts\build-exe.ps1)
# Usage : powershell -ExecutionPolicy Bypass -File tools\build-ytdlp.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$entryDir = Join-Path $root "build_exe\ytdlp_entry"
$outDir = Join-Path $root "release_bin"

New-Item -ItemType Directory -Force -Path $entryDir | Out-Null
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$entry = Join-Path $entryDir "ytdlp_main.py"
@'
"""yt-dlp standalone entry point for PyInstaller."""

import sys

from yt_dlp import main

if __name__ == "__main__":
    sys.exit(main())
'@ | Set-Content -Path $entry -Encoding utf8

Write-Host "==== Building yt-dlp.exe ====" -ForegroundColor Cyan

python -m PyInstaller --onefile --name yt-dlp --console --noconfirm --clean `
    --distpath $outDir `
    --workpath (Join-Path $root "build_exe\ytdlp_work") `
    --specpath $entryDir `
    $entry

if ($LASTEXITCODE -ne 0) { throw "yt-dlp build failed" }

$exe = Join-Path $outDir "yt-dlp.exe"
if (-not (Test-Path $exe)) { throw "yt-dlp.exe not produced" }

Write-Host ""
Write-Host ("Built: {0}  ({1:N1} MB)" -f $exe, ((Get-Item $exe).Length / 1MB)) -ForegroundColor Green
& $exe --version
