@echo off
REM Exports gold price history from the open MT5 window and uploads it to the private
REM GitHub repo (branch "data") so it can be tested on the Mac. MT5 must be open and logged in.
cd /d "%~dp0"
python tools\export_mt5_history.py M5 M15 H1
if errorlevel 1 goto :fail
git checkout -B data
git add -f data\*.csv
git -c user.name=gold-bot -c user.email=gold-bot@localhost commit -m "Price history export"
git push -f origin data
git checkout main
echo.
echo Done. Tell Claude: "data uploaded".
pause
exit /b 0
:fail
echo.
echo Export failed - copy the error above and send it to Claude.
pause
