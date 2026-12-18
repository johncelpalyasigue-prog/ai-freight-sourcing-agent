@echo off
setlocal
set "PROFILE_DIR=C:\SBAutomation\FreightAlibaba"
set "CHROME_EXE=C:\Program Files\Google\Chrome\Application\chrome.exe"
set "PROXY_ARG="
if defined FREIGHT_CHROME_PROXY set "PROXY_ARG=--proxy-server=%FREIGHT_CHROME_PROXY%"

if not exist "%PROFILE_DIR%" (
    mkdir "%PROFILE_DIR%"
)

echo Launching dedicated Freight Alibaba Chrome profile...
echo Profile folder : %PROFILE_DIR%
echo CDP debug port : 9223
echo.
echo Log in ONCE to your Alibaba Buyer account in the window that opens.
echo Completely isolated from Facebook (:9222) and your personal Chrome profile.

set "START_URL=https://www.alibaba.com/"
dir /b /a-d "%PROFILE_DIR%\Default\Sessions\Session_*" >nul 2>&1
if not errorlevel 1 set "START_URL="
dir /b /a-d "%PROFILE_DIR%\Default\Sessions\Tabs_*" >nul 2>&1
if not errorlevel 1 set "START_URL="
if exist "%PROFILE_DIR%\Default\Last Session" set "START_URL="
if exist "%PROFILE_DIR%\Default\Current Session" set "START_URL="

start "" "%CHROME_EXE%" --user-data-dir="%PROFILE_DIR%" --remote-debugging-port=9223 --no-first-run --restore-last-session %PROXY_ARG% %START_URL%
