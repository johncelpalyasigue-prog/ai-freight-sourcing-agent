@echo off
setlocal
cd /d "%~dp0"
title FreightAgent PH — 1-Click Setup & Autopilot Launcher

echo ============================================================
echo   FreightAgent PH — 1-Click Fresh-PC Setup ^& Run
echo   1. Reads all keys ^& settings from single .env file
echo   2. Installs Python venv + Frontend build (first run only)
echo   3. Launches FB :9222 + Alibaba Chat :9223 + Scraper :9224
echo   4. Starts Dashboard (:8000) + Live Autopilot Scheduler
echo ============================================================

if not exist ".env" (
    echo [SETUP] No .env found — creating .env from .env.example...
    copy /Y ".env.example" ".env" >nul
    echo.
    echo   Please paste your LLM_API_KEY and Telegram token into .env,
    echo   save the file, then close Notepad to continue automatically!
    echo.
    notepad ".env"
)

set "CHANNEL_MODE=%~1"
if "%CHANNEL_MODE%"=="" set "CHANNEL_MODE=both"
set "FREIGHT_DISABLE_WARMUP=1"
set "NO_PROXY=127.0.0.1,localhost"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "TZ=Asia/Manila"

call "%~dp0start_autopilot.bat" %CHANNEL_MODE%
