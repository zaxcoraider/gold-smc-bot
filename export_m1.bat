@echo off
REM Exports 1-minute gold history from the open MT5 window into gold-m1.zip on your Desktop.
cd /d "%~dp0"
python tools\export_mt5_history.py M1 --bars 500000
if errorlevel 1 goto :fail
powershell -NoProfile -Command "Compress-Archive -Force -Path 'data\*_M1.csv' -DestinationPath ([Environment]::GetFolderPath('Desktop') + '\gold-m1.zip')"
if errorlevel 1 goto :fail
echo.
echo Done. gold-m1.zip is on your Desktop. Send it to your Mac.
pause
exit /b 0
:fail
echo.
echo Export failed - copy the error above and send it to Claude.
pause
