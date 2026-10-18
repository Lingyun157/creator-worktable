# 数据库迁移辅助脚本
# 用法：
#   powershell -File scripts\migrate.ps1 upgrade      # 升级到最新（首次运行即建表）
#   powershell -File scripts\migrate.ps1 revision "add xxx"   # 生成增量迁移
#   powershell -File scripts\migrate.ps1 downgrade    # 回滚全部

param(
    [Parameter(Position = 0)][string]$Action = "upgrade",
    [Parameter(Position = 1)][string]$Message = "migration"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location "$root\backend"

switch ($Action) {
    "upgrade" { alembic upgrade head }
    "downgrade" { alembic downgrade base }
    "current" { alembic current }
    "history" { alembic history --verbose }
    "revision" { alembic revision --autogenerate -m $Message }
    default { Write-Host "未知操作：$Action（可用：upgrade / downgrade / current / history / revision）" }
}

Pop-Location
