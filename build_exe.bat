@echo off
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"

echo ============================================================
echo   Building Portable FreightAgentPH.exe (--onedir)
echo ============================================================

if exist "C:\Program Files\nodejs\npm.cmd" set "PATH=C:\Program Files\nodejs;%PATH%"

echo [1/3] Ensuring React Dashboard is freshly built...
pushd frontend
call npm run build
if errorlevel 1 (
    popd
    echo [ERROR] Frontend build failed.
    exit /b 1
)
popd

echo [1.5/3] Backing up existing dist\FreightAgentPH\data before PyInstaller clean...
if exist "build\_preserved_dist_data" rmdir /S /Q "build\_preserved_dist_data"
if exist "dist\FreightAgentPH\data" (
    mkdir "build\_preserved_dist_data"
    xcopy /E /I /Y "dist\FreightAgentPH\data" "build\_preserved_dist_data\data" >nul
    if exist "dist\FreightAgentPH\.env" copy /Y "dist\FreightAgentPH\.env" "build\_preserved_dist_data\.env" >nul
)

echo [2/3] Running PyInstaller (FreightAgentPH.spec)...
backend\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean FreightAgentPH.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

echo [3/3] Restoring preserved runtime data folder and running safe DB backup + migration...
if exist "build\_preserved_dist_data\data" (
    xcopy /E /I /Y "build\_preserved_dist_data\data" "dist\FreightAgentPH\data" >nul
    if exist "build\_preserved_dist_data\.env" copy /Y "build\_preserved_dist_data\.env" "dist\FreightAgentPH\.env" >nul
    rmdir /S /Q "build\_preserved_dist_data"
)
if not exist "dist\FreightAgentPH\data" mkdir "dist\FreightAgentPH\data"
if exist "dist\FreightAgentPH\data\freight_agent.db" (
    copy /Y "dist\FreightAgentPH\data\freight_agent.db" "dist\FreightAgentPH\data\freight_agent.prebuild.bak" >nul
    echo   [KEEP] Preserved existing dist\FreightAgentPH\data\freight_agent.db ^(backup: freight_agent.prebuild.bak^)
) else if exist "data\freight_agent.db" (
    copy /Y "data\freight_agent.db" "dist\FreightAgentPH\data\freight_agent.db" >nul
    echo   [SEED] Copied initial data\freight_agent.db into dist\FreightAgentPH\data\
)
if not exist "dist\FreightAgentPH\data\fb_freight_state.json" if exist "data\fb_freight_state.json" copy /Y "data\fb_freight_state.json" "dist\FreightAgentPH\data\" >nul
if not exist "dist\FreightAgentPH\data\alibaba_freight_state.json" if exist "data\alibaba_freight_state.json" copy /Y "data\alibaba_freight_state.json" "dist\FreightAgentPH\data\" >nul
if exist ".env" if not exist "dist\FreightAgentPH\.env" copy /Y ".env" "dist\FreightAgentPH\.env" >nul

echo.
echo [SUCCESS] Portable app ready at:
echo   dist\FreightAgentPH\FreightAgentPH.exe
echo Copy the whole "dist\FreightAgentPH" folder to any Windows PC and double-click FreightAgentPH.exe!
