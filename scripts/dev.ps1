# 开发模式：同时启动后端（8788）与前端 Vite 开发服务器（5173）
# 用法：powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
# 注意：这里直连 uvicorn，不走 app.main 的端口避让。若 8788 被占用，
#       改下面的 --port 以及 frontend/vite.config.ts 的 proxy target 保持一致。

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  创作者多功能工作台 - 开发模式" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# ---- 后端依赖 ----
Push-Location "$root\backend"
python -c "import fastapi, sqlalchemy" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[安装] 后端依赖..." -ForegroundColor Yellow
    python -m pip install -r requirements.txt
}

# ---- 前端依赖 ----
if (-not (Test-Path "$root\frontend\node_modules")) {
    Write-Host "[安装] 前端依赖..." -ForegroundColor Yellow
    Push-Location "$root\frontend"
    npm install
    Pop-Location
}

Write-Host "[启动] 后端 http://127.0.0.1:8788/docs" -ForegroundColor Green
$backend = Start-Process -PassThru -NoNewWindow -FilePath "python" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--reload", "--host", "127.0.0.1", "--port", "8788" `
    -WorkingDirectory "$root\backend"

Write-Host "[启动] 前端 http://127.0.0.1:5173" -ForegroundColor Green
$frontend = Start-Process -PassThru -NoNewWindow -FilePath "npm" `
    -ArgumentList "run", "dev" -WorkingDirectory "$root\frontend"

Pop-Location

Write-Host ""
Write-Host "按 Ctrl+C 停止全部进程" -ForegroundColor Cyan
try {
    Wait-Process -Id $backend.Id, $frontend.Id
} finally {
    Stop-Process -Id $backend.Id -ErrorAction SilentlyContinue
    Stop-Process -Id $frontend.Id -ErrorAction SilentlyContinue
    Write-Host "已停止。" -ForegroundColor Yellow
}
