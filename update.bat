@echo off
REM Double-click on the Windows server to download the latest bot code from GitHub.
REM Your .env (MT5 login) stays on this machine only and is never downloaded or uploaded.
cd /d "%~dp0"
git pull
echo.
echo Updated. Restart the bots: close their windows, then double-click start_both.bat.
pause
