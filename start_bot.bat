@echo off
REM Double-click this on the Windows server to start the bot. Close the window to stop it.
cd /d "%~dp0"
python -m goldbot.live
pause
