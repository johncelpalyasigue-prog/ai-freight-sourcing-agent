@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   FreightAgent PH - Full Dual-Browser Autopilot Launcher
echo   1. Dedicated Facebook Chrome (CDP :9222)
echo   2. Dedicated Alibaba Chrome (CDP :9223)
echo   3. FreightAgent PH Dashboard (:8000)
echo   4. Hermes Host Autopilot Gateway (all profiles)
echo ============================================================

echo [1/4] Launching dedicated Facebook Chrome profile (CDP :9222)...
call "%~dp0launch_fb_browser.bat"
timeout /t 2 /nobreak >nul

echo [2/4] Launching dedicated Alibaba Chrome profile (CDP :9223)...
call "%~dp0launch_alibaba_browser.bat"
timeout /t 2 /nobreak >nul

echo [3/4] Starting FreightAgent PH backend & dashboard (:8000)...
start "FreightAgent PH Server" cmd /k "cd /d ""%~dp0backend"" && .venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000"
timeout /t 3 /nobreak >nul
start "" http://127.0.0.1:8000

echo [4/4] Starting Hermes Host Autopilot Gateway (serves freight-automation + all profiles)...
echo Keep this window open (or minimized) for scheduled cron runs & Telegram commands.
hermes gateway run
