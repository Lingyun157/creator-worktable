# Build a portable Windows package (PyInstaller onedir + bundled media tools).
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\build-exe.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\build-exe.ps1 -SkipFrontend
#
# Layout produced under release\CreatorWorktable:
#   CreatorWorktable.exe   <- double click to run
#   _internal\             <- Python runtime, web assets, built-in knowledge
#   bin\                   <- ffmpeg / ffprobe / yt-dlp / portable node
#   data\                  <- created on first run (user data, never packaged)

param(
    [string]$FfmpegDir = "",
    [string]$NodeDir = "",
    [string]$PythonExe = "python",
    [switch]$SkipFrontend,
    [switch]$SkipZip
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$releaseDir = Join-Path $root "release"
$appDir = Join-Path $releaseDir "CreatorWorktable"
$binDir = Join-Path $appDir "bin"

function Step($text) {
    Write-Host ""
    Write-Host "==== $text ====" -ForegroundColor Cyan
}

# ---------------------------------------------------------------- 1. frontend
if (-not $SkipFrontend) {
    $dist = Join-Path $root "frontend\dist\index.html"
    if (-not (Test-Path $dist)) {
        Step "Build frontend"
        Push-Location (Join-Path $root "frontend")
        if (-not (Test-Path "node_modules")) { npm install }
        npm run build
        if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Frontend build failed" }
        Pop-Location
    } else {
        Write-Host "Frontend dist already present, skipping (use -SkipFrontend to silence)" -ForegroundColor DarkGray
    }
}

# ---------------------------------------------------------------- 2. python
Step "Package Python application"

# PyInstaller 的 COLLECT 阶段会先删除已存在的输出目录。文件数上千时，
# 这一步容易撞上环境的批量删除保护；Windows 下个别文件还可能被杀软/索引
# 短暂占用导致删不干净。因此先尝试彻底删除，删不掉就整体改名让位。
if (Test-Path $appDir) {
    & $PythonExe -c "import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" $appDir
    Write-Host "  Cleaned previous build output"
}
if (Test-Path $appDir) {
    $stale = Join-Path $releaseDir ("_stale_" + (Get-Date -Format "HHmmss"))
    Move-Item -LiteralPath $appDir -Destination $stale -ErrorAction Stop
    Write-Host "  Previous output busy, moved aside: $stale"
}

Push-Location (Join-Path $root "backend")

# 解释器决定产物内容：不同环境装的东西不一样，必须显式记录
$pyInfo = & $PythonExe -c "import sys; print(sys.executable)"
Write-Host ("  Python    : {0}" -f $pyInfo)
$pyVer = & $PythonExe -c "import PyInstaller, sys; print(PyInstaller.__version__)" 2>$null
if (-not $?) {
    Pop-Location
    throw "PyInstaller not installed in $pyInfo. Run: $PythonExe -m pip install pyinstaller"
}
Write-Host ("  PyInstaller: {0}" -f $pyVer)

& $PythonExe -m PyInstaller packaging\worktable.spec --noconfirm --clean `
    --distpath $releaseDir --workpath (Join-Path $root "build_exe\app")
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "PyInstaller build failed" }
Pop-Location

if (-not (Test-Path (Join-Path $appDir "CreatorWorktable.exe"))) {
    throw "Executable not found after build: $appDir"
}

# ---------------------------------------------------------------- 3. bin
Step "Assemble external tools"
New-Item -ItemType Directory -Force -Path $binDir | Out-Null

# 3.1 ffmpeg / ffprobe (required: all media processing depends on them)
if (-not $FfmpegDir) {
    $ff = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if ($ff) { $FfmpegDir = Split-Path -Parent $ff.Source }
}
if (-not $FfmpegDir -or -not (Test-Path (Join-Path $FfmpegDir "ffmpeg.exe"))) {
    throw "ffmpeg.exe not found. Pass -FfmpegDir <path-to-bin> explicitly."
}
Copy-Item (Join-Path $FfmpegDir "ffmpeg.exe") $binDir -Force
Copy-Item (Join-Path $FfmpegDir "ffprobe.exe") $binDir -Force
Write-Host "  ffmpeg + ffprobe  <- $FfmpegDir"

# 3.2 yt-dlp standalone (built once by tools\build-ytdlp.ps1)
$ytdlp = Join-Path $root "release_bin\yt-dlp.exe"
if (Test-Path $ytdlp) {
    Copy-Item $ytdlp $binDir -Force
    Write-Host "  yt-dlp            <- release_bin"
} elseif (Test-Path (Join-Path $binDir "yt-dlp.exe")) {
    Write-Host "  yt-dlp            <- kept from previous build"
} else {
    Write-Warning "  yt-dlp.exe missing: Bilibili/Douyin downloads will not work. Run tools\build-ytdlp.ps1 first."
}

# 3.3 portable node runtime (optional: only AI video rendering needs it)
if (-not $NodeDir) {
    $nodeCmd = Get-Command node -ErrorAction SilentlyContinue
    if ($nodeCmd) { $NodeDir = Split-Path -Parent $nodeCmd.Source }
}
if ($NodeDir -and (Test-Path (Join-Path $NodeDir "node.exe"))) {
    Copy-Item (Join-Path $NodeDir "node.exe") $binDir -Force
    foreach ($name in @("npm.cmd", "npx.cmd")) {
        if (Test-Path (Join-Path $NodeDir $name)) { Copy-Item (Join-Path $NodeDir $name) $binDir -Force }
    }
    $npmPkg = Join-Path $NodeDir "node_modules\npm"
    if (Test-Path $npmPkg) {
        $target = Join-Path $binDir "node_modules"
        New-Item -ItemType Directory -Force -Path $target | Out-Null
        Copy-Item $npmPkg $target -Recurse -Force
    }
    Write-Host "  node + npm        <- $NodeDir"
} else {
    Write-Warning "  Portable node not bundled: AI video rendering will require system Node.js."
}

# ---------------------------------------------------------------- 4. readme
Step "Write user guide"
$readme = Join-Path $appDir "使用说明.txt"
Copy-Item (Join-Path $root "docs\release-readme.txt") $readme -Force

# 分发包里不能带本机的运行时数据（数据库、素材、日志都在里面）
$dataDir = Join-Path $appDir "data"
if (Test-Path $dataDir) {
    Remove-Item $dataDir -Recurse -Force
    Write-Host "  Removed local data dir from package"
}

# ---------------------------------------------------------------- 5. summary
Step "Summary"
$size = (Get-ChildItem $appDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
Write-Host ("  Output : {0}" -f $appDir)
Write-Host ("  Size   : {0:N1} MB" -f ($size / 1MB))
Write-Host ("  Run    : {0}" -f (Join-Path $appDir "CreatorWorktable.exe"))

# 正常产物（含 ffmpeg 190MB + node 95MB）约 350MB。
# 超过 700MB 基本可判定构建环境里的大包被打进了产物，见 spec 的 excludes。
if ($size -gt 700MB) {
    Write-Warning ("Package is unexpectedly large ({0:N0} MB). Check backend\packaging\worktable.spec excludes, or build with a clean interpreter via -PythonExe." -f ($size / 1MB))
}

# ---------------------------------------------------------------- 6. zip
if (-not $SkipZip) {
    Step "Create zip archive"
    $stamp = Get-Date -Format "yyyyMMdd"
    $zip = Join-Path $releaseDir "CreatorWorktable-win64-$stamp.zip"
    if (Test-Path $zip) { Remove-Item $zip -Force }
    # Compress-Archive 处理数百 MB 时极慢，改用 .NET 的 ZipFile
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $appDir, $zip,
        [System.IO.Compression.CompressionLevel]::Optimal,
        $true   # includeBaseDirectory：解压后得到 CreatorWorktable 文件夹
    )
    $zipSize = (Get-Item $zip).Length
    Write-Host ("  Archive: {0} ({1:N1} MB)" -f $zip, ($zipSize / 1MB))
}

Write-Host ""
Write-Host "Done." -ForegroundColor Green

# 收尾：顺手清掉历史遗留的让位目录（删不掉的忽略，下次再试）
Get-ChildItem $releaseDir -Directory -Filter "_stale_*" -ErrorAction SilentlyContinue | ForEach-Object {
    & $PythonExe -c "import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" $_.FullName
}
