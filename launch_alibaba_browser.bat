@echo off
setlocal
set "PROFILE_DIR=C:\SBAutomation\FreightAlibaba"
set "CHROME_EXE=C:\Program Files\Google\Chrome\Application\chrome.exe"

if not exist "%PROFILE_DIR%" (
    mkdir "%PROFILE_DIR%"
)

echo Launching dedicated Freight Alibaba Chrome profile...
echo Profile folder : %PROFILE_DIR%
echo CDP debug port : 9223
echo.
echo Log in ONCE to your Alibaba Buyer account in the window that opens.
echo Completely isolated from Facebook (:9222) and your personal Chrome profile.

start "" "%CHROME_EXE%" --user-data-dir="%PROFILE_DIR%" --remote-debugging-port=9223 --no-first-run --restore-last-session "https://www.alibaba.com/"
