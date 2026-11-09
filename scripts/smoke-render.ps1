# 前端页面无头渲染冒烟测试
#
# 用途：用系统已安装的 Chrome/Edge 无头模式真实渲染每个页面，
#       检查关键 DOM 是否出现、是否有「未知自定义元素」残留（如 <el-textarea>）。
#       这类问题 vite build 与 vue-tsc 都不会报错，只能靠真实渲染发现。
#
# 用法（需先启动后端）：
#   powershell -ExecutionPolicy Bypass -File scripts\smoke-render.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\smoke-render.ps1 -Base http://127.0.0.1:8788

param([string]$Base = "http://127.0.0.1:8788")

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

# Chrome 的 --dump-dom 输出 UTF-8，而 PowerShell 5.1 默认按系统 ANSI 解码管道。
# 不修正会把 DOM 里的中文解成乱码，导致下面所有关键词匹配全部误判为「缺少内容」。
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

# ---- 找浏览器 ----
$browser = @(
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $browser) {
    Write-Host "[跳过] 未找到 Chrome/Edge，无法执行渲染冒烟测试" -ForegroundColor Yellow
    exit 0
}
Write-Host "浏览器：$browser" -ForegroundColor Cyan

# ---- 页面与期望出现的 DOM 标记 ----
$pages = @(
    @{ name = "首页";       hash = "#/";          expect = @("素材总数", "下载成功率", "活跃任务") },
    @{ name = "视频下载";   hash = "#/download";  expect = @("<textarea", "开始解析", "支持平台", "每行一条链接") },
    @{ name = "素材库";     hash = "#/materials"; expect = @("素材", "搜索", "分类") },
    @{ name = "创作工具";   hash = "#/tools";     expect = @("格式转换", "片段截取", "音视频分离", "封面裁剪") },
    @{ name = "下载记录";   hash = "#/records";   expect = @("下载记录", "刷新", "清理历史任务") },
    @{ name = "设置";       hash = "#/settings";  expect = @("存储", "下载", "依赖", "主题") }
)

$tmp = Join-Path $env:TEMP "wt_render"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null

$failed = 0
Write-Host ""
Write-Host ("=" * 68)
Write-Host "前端页面无头渲染冒烟测试  ($Base)"
Write-Host ("=" * 68)

foreach ($page in $pages) {
    $url = "$Base/$($page.hash)"
    $file = Join-Path $tmp "$($page.name).html"
    # Chrome 会往 stderr 打一些无害噪音（os_integration 等）。PS 5.1 会把外部
    # 命令的 stderr 当成 ErrorRecord，配合 Stop 策略会直接中断整个脚本。
    $ErrorActionPreference = "Continue"
    & $browser --headless=new --disable-gpu --no-sandbox --virtual-time-budget=8000 `
        --dump-dom $url 2>$null | Out-File -FilePath $file -Encoding utf8
    $ErrorActionPreference = "Stop"
    $dom = Get-Content $file -Raw -ErrorAction SilentlyContinue

    $problems = @()
    if (-not $dom -or $dom.Length -lt 2000) { $problems += "DOM 过小（可能白屏）" }

    # 1) 未知自定义元素残留（形如 <el-xxx 且不是真实 Element Plus 组件）
    $custom = [regex]::Matches($dom, '<(el-[a-z0-9-]+)') | ForEach-Object { $_.Groups[1].Value } | Select-Object -Unique
    if ($custom -contains "el-textarea") { $problems += "残留未知标签 <el-textarea>" }

    # 2) 期望出现的标记
    $missing = @()
    foreach ($kw in $page.expect) {
        if ($dom -notmatch [regex]::Escape($kw)) { $missing += $kw }
    }
    if ($missing.Count) { $problems += "缺少关键内容：$($missing -join '、')" }

    if ($problems.Count) {
        $failed++
        Write-Host ("  [FAIL] {0,-10} {1}" -f $page.name, ($problems -join "；")) -ForegroundColor Red
    } else {
        Write-Host ("  [PASS] {0,-10} DOM {1} KB" -f $page.name, [math]::Round($dom.Length / 1024)) -ForegroundColor Green
    }
}

Write-Host ("=" * 68)
if ($failed) {
    Write-Host "结果：$failed 个页面存在问题" -ForegroundColor Red
    exit 1
}
Write-Host "结果：全部页面渲染正常 ✅" -ForegroundColor Green
exit 0
