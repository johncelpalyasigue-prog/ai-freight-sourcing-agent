@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   FreightAgent PH - Portable 1-Click PC Launcher
echo   (Zero Hermes CLI needed - works in ANY folder / username!)
echo   1. Auto-setup Python venv + React Dashboard (first run only)
echo   2. Dedicated Facebook Chrome (CDP :9222)
echo   3. Dedicated Alibaba Chrome (CDP :9223)
echo   4. FreightAgent PH Dashboard (:8000)
echo   5. 24/7 Autopilot Scheduler + Telegram Boss Bot (Qwen 3.8)
echo ============================================================

if not exist "backend\.venv\Scripts\python.exe" (
    echo [Setup 1/3] Creating Python virtual environment and installing packages...
    python -m venv backend\.venv
    if errorlevel 1 (
        echo ERROR: Python 3.12+ not found. Please install Python from python.org first.
        pause
        exit /b 1
    )
    backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
    echo [Setup 2/3] Installing Playwright browser runtime...w
    backend\.venv\Scripts\playwright.exe install chromium
)

if not exist "frontend\dist\index.html" (
    echo [Setup 3/3] Building React Dashboard UI...
    pushd frontend
    call npm ci
    if errorlevel 1 call npm install
    call npm run build
    popd
)

echo.
echo [1/4] Launching dedicated Facebook Chrome (CDP :9222)...
call "%~dp0launch_fb_browser.bat"
timeout /t 2 /nobreak >nul

echo [2/4] Launching dedicated Alibaba Chrome (CDP :9223)...
call "%~dp0launch_alibaba_browser.bat"
timeout /t 2 /nobreak >nul

echo [3/4] Starting FreightAgent PH Backend & Dashboard (:8000)...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
timeout /t 1 /nobreak >nul
start "FreightAgent PH Server" cmd /k "cd /d ""%~dp0backend"" && .venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000"
timeout /t 4 /nobreak >nul
start "" http://127.0.0.1:8000

echo [4/4] Starting 24/7 Autopilot Scheduler + Telegram Boss Bot...
echo Keep this window open (or minimized). First time on this PC: log in once in both Chrome windows!
set NO_PROXY=127.0.0.1,localhost
set TZ=Asia/Manila
set CLOUD_TELEGRAM_POLLER=1
backend\.venv\Scripts\python.exe scripts\cloud_scheduler.py
