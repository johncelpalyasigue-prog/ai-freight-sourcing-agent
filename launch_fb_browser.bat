@echo off
setlocal
set "PROFILE_DIR=C:\SBAutomation\FreightFB"
set "CHROME_EXE=C:\Program Files\Google\Chrome\Application\chrome.exe"

if not exist "%PROFILE_DIR%" (
    mkdir "%PROFILE_DIR%"
)

echo Launching dedicated Freight Facebook Chrome profile...
echo Profile folder : %PROFILE_DIR%
echo CDP debug port : 9222
echo.
echo Log in ONCE to your dedicated work Facebook account in the window that opens.
echo Your personal Chrome profile is completely separate and untouched.

set "START_URL=https://www.facebook.com/"
dir /b /a-d "%PROFILE_DIR%\Default\Sessions\Session_*" >nul 2>&1
if not errorlevel 1 set "START_URL="
dir /b /a-d "%PROFILE_DIR%\Default\Sessions\Tabs_*" >nul 2>&1
if not errorlevel 1 set "START_URL="
if exist "%PROFILE_DIR%\Default\Last Session" set "START_URL="
if exist "%PROFILE_DIR%\Default\Current Session" set "START_URL="

start "" "%CHROME_EXE%" --user-data-dir="%PROFILE_DIR%" --remote-debugging-port=9222 --no-first-run --restore-last-session %START_URL%
