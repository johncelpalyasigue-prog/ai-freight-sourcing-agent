@echo off
title FreightAgent PH — Dedicated Alibaba Scraper Chrome (CDP :9224)
set "PROFILE_DIR=C:\SBAutomation\FreightScraper"
if not exist "%PROFILE_DIR%" mkdir "%PROFILE_DIR%"

set "CHROME_EXE="
if exist "C:\Program Files\Google\Chrome\Application\chrome.exe" set "CHROME_EXE=C:\Program Files\Google\Chrome\Application\chrome.exe"
if "%CHROME_EXE%"=="" if exist "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe" set "CHROME_EXE=C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
if "%CHROME_EXE%"=="" if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" set "CHROME_EXE=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"

if "%CHROME_EXE%"=="" (
    echo [ERROR] Google Chrome not found!
    pause
    exit /b 1
)

echo Launching Dedicated Alibaba Scraper Chrome (CDP :9224, isolated from :9223 Chat)...
set "PROXY_ARG="
if defined FREIGHT_CHROME_PROXY set "PROXY_ARG=--proxy-server=%FREIGHT_CHROME_PROXY%"
start "" "%CHROME_EXE%" --user-data-dir="%PROFILE_DIR%" --remote-debugging-port=9224 --no-first-run %PROXY_ARG% "https://www.alibaba.com/"
