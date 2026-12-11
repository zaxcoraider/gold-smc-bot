@echo off
REM Keeps ONE bot running 24/7: if it crashes or stops, it starts again after 30 seconds.
REM   run_forever.bat                  = M5 bot
REM   run_forever.bat config_m1.toml   = M1 bot
REM To stop it for good: close this window.
cd /d "%~dp0"
:again
if "%~1"=="" (python -m goldbot.live) else (python -m goldbot.live --config %1)
echo.
echo %date% %time%  The bot stopped. Restarting in 30 seconds. Close this window to stop it for good.
timeout /t 30 /nobreak >nul
goto again
