@echo off
setlocal
cd /d "%~dp0"

set "CHANNEL_MODE=%~1"
if "%CHANNEL_MODE%"=="" set "CHANNEL_MODE=both"
if /I "%CHANNEL_MODE%"=="facebook" set "CHANNEL_MODE=fb"
if /I "%CHANNEL_MODE%"=="fb_only" set "CHANNEL_MODE=fb"
if /I "%CHANNEL_MODE%"=="alibaba_only" set "CHANNEL_MODE=alibaba"

echo ============================================================
echo   FreightAgent PH - Portable 1-Click PC Launcher
echo   Mode: %CHANNEL_MODE%   (options: both ^| fb ^| alibaba)
echo   (Zero Hermes CLI needed - works in ANY folder / username!)
echo   1. Auto-setup Python venv + React Dashboard (first run only)
echo   2. Selected Chrome CDP profile(s) (:9222 FB / :9223 Alibaba)
echo   3. FreightAgent PH Dashboard (:8000)
echo   4. 24/7 Autopilot Scheduler + Telegram Boss Bot (Qwen 3.8)
echo ============================================================

if not exist "data" mkdir "data"
if exist "data\automation_paused.flag" del /q "data\automation_paused.flag" >nul 2>&1
if /I "%CHANNEL_MODE%"=="fb" (
    if exist "data\fb_paused.flag" del /q "data\fb_paused.flag" >nul 2>&1
    echo alibaba_paused> "data\alibaba_paused.flag"
) else if /I "%CHANNEL_MODE%"=="alibaba" (
    if exist "data\alibaba_paused.flag" del /q "data\alibaba_paused.flag" >nul 2>&1
    echo fb_paused> "data\fb_paused.flag"
) else (
    if exist "data\fb_paused.flag" del /q "data\fb_paused.flag" >nul 2>&1
    if exist "data\alibaba_paused.flag" del /q "data\alibaba_paused.flag" >nul 2>&1
)

rem Auto-use the OpenHop local proxy when listening (Chromium ignores shell HTTP_PROXY on Windows).
rem When OpenHop is up, bridge Chrome through scripts\doh_proxy.py so *.en.alibaba.com
rem storefronts resolve to live Akamai edges over DoH instead of dead router-DNS IPs.
if not defined FREIGHT_CHROME_PROXY (
    netstat -ano | findstr /C:"127.0.0.1:41987" | findstr /I "LISTENING" >nul 2>&1
    if not errorlevel 1 (
        netstat -ano | findstr /C:"127.0.0.1:41988" | findstr /I "LISTENING" >nul 2>&1
        if errorlevel 1 (
            start "FreightDoHProxy" /min "backend\.venv\Scripts\python.exe" "scripts\doh_proxy.py"
            timeout /t 2 /nobreak >nul
        )
        netstat -ano | findstr /C:"127.0.0.1:41988" | findstr /I "LISTENING" >nul 2>&1
        if not errorlevel 1 set "FREIGHT_CHROME_PROXY=http://127.0.0.1:41988"
    )
    if not defined FREIGHT_CHROME_PROXY (
        netstat -ano | findstr /C:"127.0.0.1:41987" | findstr /I "LISTENING" >nul 2>&1
        if not errorlevel 1 set "FREIGHT_CHROME_PROXY=http://127.0.0.1:41987"
    )
)
if defined FREIGHT_CHROME_PROXY echo [PROXY] Chrome will use %FREIGHT_CHROME_PROXY%

if not exist "backend\.venv\Scripts\python.exe" (
    echo [Setup 1/3] Creating Python virtual environment and installing packages...
    python -m venv backend\.venv
    if errorlevel 1 (
        echo ERROR: Python 3.12+ not found. Please install Python from python.org first.
        pause
        exit /b 1
    )
    backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
    echo [Setup 2/3] Installing Playwright browser runtime...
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
if /I not "%CHANNEL_MODE%"=="alibaba" (
    echo [1/4] Launching dedicated Facebook Chrome (CDP :9222^)...
    call "%~dp0launch_fb_browser.bat"
    timeout /t 2 /nobreak >nul
) else (
    echo [1/4] Skipping Facebook Chrome (Alibaba-only mode^).
)

if /I not "%CHANNEL_MODE%"=="fb" (
    echo [2/4] Launching dedicated Alibaba Chrome (CDP :9223^)...
    call "%~dp0launch_alibaba_browser.bat"
    timeout /t 2 /nobreak >nul
) else (
    echo [2/4] Skipping Alibaba Chrome (Facebook-only mode^).
)

echo [3/4] Starting FreightAgent PH Backend ^& Dashboard (:8000)...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
timeout /t 1 /nobreak >nul
start "FreightAgent PH Server" /D "%~dp0backend" cmd /k ".venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000"
timeout /t 4 /nobreak >nul
start "" http://127.0.0.1:8000

echo [4/4] Starting 24/7 Autopilot Scheduler (%CHANNEL_MODE%) + Telegram Boss Bot...
echo Keep this window open (or minimized). First time on this PC: log in once in the opened Chrome window(s)!
set NO_PROXY=127.0.0.1,localhost
set TZ=Asia/Manila
set CLOUD_TELEGRAM_POLLER=1
backend\.venv\Scripts\python.exe scripts\cloud_scheduler.py --channel %CHANNEL_MODE%
if errorlevel 1 (
    echo [ERROR] cloud_scheduler.py exited with an error.
    pause
)
