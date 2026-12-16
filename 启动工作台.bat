@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

cd /d "%~dp0"

echo ============================================================
echo   Chuangzuo Workbench - Quick Start
echo ============================================================
echo.

REM ---- Pick a Python that can import playwright (prefer local installs) ----
REM 抖音原生解析依赖 playwright；PATH 里的 python 可能是 Windows Store 占位符，
REM 因此逐个探测本机解释器，优先选用依赖齐全的本地环境，避免静默降级到模拟数据。
set "PY_CMD="
set "HAS_PW="
for %%P in ("py -3" "python" "D:\miniconda\MiniConda\python.exe" "%USERPROFILE%\miniconda3\python.exe" "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%LOCALAPPDATA%\Programs\Python\Python312\python.exe") do (
    if not defined PY_CMD (
        %%~P -c "import fastapi, sqlalchemy, pydantic_settings, playwright" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CMD=%%~P"
            set "HAS_PW=1"
        )
    )
)

REM 回退：至少能跑后端但没有 playwright，此时明确警告，不假装解析可用。
if not defined PY_CMD (
    for %%P in ("py -3" "python") do (
        if not defined PY_CMD (
            %%~P -c "import fastapi, sqlalchemy, pydantic_settings" >nul 2>&1
            if not errorlevel 1 set "PY_CMD=%%~P"
        )
    )
)
if not defined PY_CMD (
    echo [ERROR] No usable Python found. Please install Python 3.10+ with dependencies.
    echo         Download: https://www.python.org/downloads/
    pause
    exit /b 1
)
if not defined HAS_PW (
    echo [WARN] %PY_CMD% 缺少 playwright，抖音原生解析可能降级为模拟数据。
    echo         Fix: %PY_CMD% -m pip install -r backend\requirements.txt
    echo.
)

REM ---- Check backend dependencies ----
%PY_CMD% -c "import fastapi, sqlalchemy, pydantic_settings" >nul 2>&1
if errorlevel 1 (
    echo [INSTALL] Installing backend dependencies...
    cd /d "%~dp0backend"
    %PY_CMD% -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install backend dependencies.
        pause
        exit /b 1
    )
    cd /d "%~dp0"
)

REM ---- Check frontend build ----
if not exist "%~dp0frontend\dist\index.html" (
    echo [BUILD] Frontend not built, building...

    where npm >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] npm not found. Please install Node.js.
        echo         Download: https://nodejs.org/
        pause
        exit /b 1
    )

    if not exist "%~dp0frontend\node_modules" (
        echo [INSTALL] Installing frontend dependencies...
        cd /d "%~dp0frontend"
        call npm install
        if errorlevel 1 (
            echo [ERROR] Failed to install frontend dependencies.
            pause
            exit /b 1
        )
        cd /d "%~dp0"
    )

    cd /d "%~dp0frontend"
    call npm run build
    if errorlevel 1 (
        echo [ERROR] Frontend build failed.
        pause
        exit /b 1
    )
    cd /d "%~dp0"
    echo [BUILD] Frontend build completed.
    echo.
)

REM ---- Start backend ----
REM 走 launcher：自带端口避让（默认 8788，被占用自动顺延）、单实例检测、自动开浏览器。
REM 不要改成 `python -m app.main`：那样会绕开端口避让，遇到端口被占用只会抛 WinError。
echo [START] Starting. Actual URL is printed below ^(default port 8788^)
echo [EXIT]  Press Ctrl+C to stop.
echo.

cd /d "%~dp0backend"
%PY_CMD% -m launcher

endlocal
pause