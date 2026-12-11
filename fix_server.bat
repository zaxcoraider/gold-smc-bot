@echo off
REM Run once on the server: right-click > Run as administrator.
REM Stops Windows Update from restarting the server by itself and makes both bots start at login.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0fix_server.ps1"
pause
