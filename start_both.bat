@echo off
REM Updates the bot, then starts the M5 and M1 bots in two separate windows.
REM MT5 must be open, logged in to the DEMO account, with Algo Trading turned on (green).
cd /d "%~dp0"
git pull
start "Gold bot M5" cmd /k python -m goldbot.live
start "Gold bot M1" cmd /k python -m goldbot.live --config config_m1.toml
echo.
echo Two bot windows were opened: "Gold bot M5" and "Gold bot M1". Keep them open.
echo To stop a bot: click its window and press Ctrl+C (or close the window).
pause
