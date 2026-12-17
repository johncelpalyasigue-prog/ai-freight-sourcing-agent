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

start "" "%CHROME_EXE%" --user-data-dir="%PROFILE_DIR%" --remote-debugging-port=9222 --no-first-run --restore-last-session "https://www.facebook.com/"
