# 生产构建：构建 Vue3 前端产物到 frontend/dist，由 FastAPI 直接托管
# 用法：powershell -ExecutionPolicy Bypass -File scripts\build.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Host "==== 构建前端 ====" -ForegroundColor Cyan
Push-Location "$root\frontend"
if (-not (Test-Path "node_modules")) {
    npm install
}
npm run build
if ($LASTEXITCODE -ne 0) {
    Pop-Location
    throw "前端构建失败"
}
Pop-Location

Write-Host ""
Write-Host "构建完成，产物：$root\frontend\dist" -ForegroundColor Green
Write-Host "启动服务：cd backend; python -m app.main" -ForegroundColor Green
Write-Host "访问地址：http://127.0.0.1:8788" -ForegroundColor Green
