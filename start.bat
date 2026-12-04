@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   China-to-PH Freight Forwarder Automation Agent
echo ============================================================

if not exist "backend\.venv\Scripts\python.exe" (
    echo [1/3] Creating Python virtual environment...
    python -m venv backend\.venv
    backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
)

if not exist "frontend\dist\index.html" (
    echo [2/3] Building React dashboard...
    pushd frontend
    call npm install
    call npm run build
    popd
)

echo [3/3] Restarting Freight Forwarder Automation Agent at http://127.0.0.1:8000 ...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
timeout /t 1 /nobreak >nul
start "" http://127.0.0.1:8000
cd backend
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
