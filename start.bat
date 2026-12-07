@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   China-to-PH Freight Forwarder Automation Agent
echo ============================================================

if not exist "backend\.venv\Scripts\uvicorn.exe" (
    echo [1/3] Setting up Python virtual environment...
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
    echo [2/3] Building React dashboard...
    pushd frontend
    call npm install
    if errorlevel 1 (
        popd
        echo [ERROR] npm install failed. Check Node.js installation.
        pause
        exit /b 1
    )
    call npm run build
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend build failed.
        pause
        exit /b 1
    )
    popd
)

echo [3/3] Restarting Freight Forwarder Automation Agent at http://127.0.0.1:8000 ...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
timeout /t 1 /nobreak >nul
start "" http://127.0.0.1:8000
cd backend
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
