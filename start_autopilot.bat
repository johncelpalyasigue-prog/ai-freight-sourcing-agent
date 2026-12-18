@echo off
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"

set "CHANNEL_MODE=%~1"
if "%CHANNEL_MODE%"=="" set "CHANNEL_MODE=both"
if /I "%CHANNEL_MODE%"=="facebook" set "CHANNEL_MODE=fb"
if /I "%CHANNEL_MODE%"=="fb_only" set "CHANNEL_MODE=fb"
if /I "%CHANNEL_MODE%"=="alibaba_only" set "CHANNEL_MODE=alibaba"

echo ============================================================
echo   FreightAgent PH - Full Dual-Browser Autopilot Launcher
echo   Mode: %CHANNEL_MODE%   (options: both ^| fb ^| alibaba)
echo   1. Dedicated Facebook Chrome (CDP :9222)
echo   2. Dedicated Alibaba Chrome (CDP :9223)
echo   3. FreightAgent PH Dashboard (:8000)
echo   4. Autopilot Scheduler (Hermes Gateway or cloud_scheduler.py)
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

if not exist "backend\.venv\Scripts\uvicorn.exe" (
    echo [0/4] Setting up Python virtual environment...
    if not exist "backend\.venv\Scripts\python.exe" (
        python -m venv backend\.venv
    )
    backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install backend Python requirements.
        pause
        exit /b 1
    )
)

if exist "C:\Program Files\nodejs\npm.cmd" (
    set "PATH=C:\Program Files\nodejs;%PATH%"
)

if not exist "frontend\dist\index.html" (
    echo [0/4] Building React dashboard...
    pushd frontend
    call npm install && call npm run build
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend build failed.
        pause
        exit /b 1
    )
    popd
)

if /I not "%CHANNEL_MODE%"=="alibaba" (
    echo [1/4] Launching dedicated Facebook Chrome profile (CDP :9222^)...
    call "%~dp0launch_fb_browser.bat"
    timeout /t 2 /nobreak >nul
) else (
    echo [1/4] Skipping Facebook Chrome (Alibaba-only mode^).
)

if /I not "%CHANNEL_MODE%"=="fb" (
    echo [2/4] Launching dedicated Alibaba Chat (:9223^) + Parallel Scraper (:9224^)...
    call "%~dp0launch_alibaba_browser.bat"
    timeout /t 2 /nobreak >nul
    call "%~dp0launch_scraper_browser.bat"
    timeout /t 2 /nobreak >nul
) else (
    echo [2/4] Skipping Alibaba Chrome (Facebook-only mode^).
)

echo [3/4] Starting FreightAgent PH backend ^& dashboard (:8000)...
if exist "C:\Users\User\Desktop\Star-Office-UI\start_star_office.bat" (
    call "C:\Users\User\Desktop\Star-Office-UI\start_star_office.bat" --bg
)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
timeout /t 1 /nobreak >nul
start "FreightAgent PH Server" /D "%~dp0backend" cmd /k ".venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000"
timeout /t 3 /nobreak >nul
start "" http://127.0.0.1:8000

echo [4/4] Starting built-in Python Autopilot Scheduler (scripts\cloud_scheduler.py)...
echo Immediate scrape + minute-based FB & Alibaba outreach/reply schedule active.
echo Keep this window open (or minimized) for all cron jobs, watchdog, and Telegram commands.
backend\.venv\Scripts\python.exe scripts\cloud_scheduler.py --channel %CHANNEL_MODE%
if errorlevel 1 (
    echo [ERROR] cloud_scheduler.py exited with an error.
    pause
)
goto :eof
