@echo off
REM Run once on the server. After that, every time Windows logs in (for example after a restart
REM by Windows Update), both bots start by themselves.
REM To undo: delete "Gold bot.lnk" from the Startup folder (Win+R, type shell:startup).
cd /d "%~dp0"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Gold bot.lnk'); $s.TargetPath='%~dp0start_both.bat'; $s.Arguments='auto'; $s.WorkingDirectory='%~dp0'; $s.Save()"
echo.
echo Done. Both bots will now start by themselves whenever this Windows user logs in.
pause
