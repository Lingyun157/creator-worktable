@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

cd /d "%~dp0"

echo ============================================================
echo   Chuangzuo Workbench - Quick Start
echo ============================================================
echo.

REM ---- Check Python ----
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.10+.
    echo         Download: https://www.python.org/downloads/
    pause
    exit /b 1
)

REM ---- Check backend dependencies ----
python -c "import fastapi, sqlalchemy, pydantic_settings" >nul 2>&1
if errorlevel 1 (
    echo [INSTALL] Installing backend dependencies...
    cd /d "%~dp0backend"
    python -m pip install -r requirements.txt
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
python -m launcher

endlocal
pause