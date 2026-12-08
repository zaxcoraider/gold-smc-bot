@echo off
REM Starts only the 1-minute bot. Close the window to stop it.
cd /d "%~dp0"
python -m goldbot.live --config config_m1.toml
pause
