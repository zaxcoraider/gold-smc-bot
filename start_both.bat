@echo off
REM Updates the bot, then starts the M5 and M1 bots in two windows that restart themselves if they stop.
REM MT5 must be logged in to the DEMO account with Algo Trading turned on (green).
REM The bot opens MT5 by itself if it is not open yet.
cd /d "%~dp0"
git pull
start "Gold bot M5" cmd /c run_forever.bat
start "Gold bot M1" cmd /c run_forever.bat config_m1.toml
echo.
echo Two bot windows were opened: "Gold bot M5" and "Gold bot M1". Keep them open.
echo To stop a bot for good: close its window.
if /i not "%~1"=="auto" pause
