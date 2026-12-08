@echo off
REM Exports gold price history from the open MT5 window and saves it as gold-data.zip
REM on your Desktop. MT5 must be open and logged in.
cd /d "%~dp0"
python tools\export_mt5_history.py M5 M15 M30 H1
if errorlevel 1 goto :fail
powershell -NoProfile -Command "Compress-Archive -Force -Path 'data\*.csv' -DestinationPath ([Environment]::GetFolderPath('Desktop') + '\gold-data.zip')"
if errorlevel 1 goto :fail
echo.
echo Done. gold-data.zip is on your Desktop. Send it to your Mac (Google Drive, email, USB...).
pause
exit /b 0
:fail
echo.
echo Export failed - copy the error above and send it to Claude.
pause
