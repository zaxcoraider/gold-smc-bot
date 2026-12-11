# Makes the server keep the bots running 24/7. Safe to run more than once.
#  1. Windows Update: download updates, but never install them or restart by itself.
#  2. Both bots start by themselves whenever Windows logs in.
$ErrorActionPreference = "Stop"
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
           ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { Write-Host "Please run this as Administrator (right-click fix_server.bat > Run as administrator)." -ForegroundColor Red; exit 1 }

Write-Host "`n=== 1. Windows Update: no automatic install or restart" -ForegroundColor Cyan
$au = "HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"
New-Item -Path $au -Force | Out-Null
Set-ItemProperty $au -Name NoAutoUpdate -Value 0 -Type DWord                     # keep checking for updates
Set-ItemProperty $au -Name AUOptions -Value 3 -Type DWord                        # 3 = download only, you choose when to install
Set-ItemProperty $au -Name NoAutoRebootWithLoggedOnUsers -Value 1 -Type DWord    # never restart while you are logged in
Write-Host "Done. Updates are downloaded but only installed when you choose (do it on a Saturday)."

Write-Host "`n=== 2. Start both bots whenever Windows logs in" -ForegroundColor Cyan
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$lnk = Join-Path ([Environment]::GetFolderPath("Startup")) "Gold bot.lnk"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = Join-Path $here "start_both.bat"
$s.Arguments = "auto"
$s.WorkingDirectory = $here
$s.Save()
Write-Host "Done: $lnk"

Write-Host "`n=== Check" -ForegroundColor Cyan
Get-ItemProperty $au | Select-Object NoAutoUpdate, AUOptions, NoAutoRebootWithLoggedOnUsers | Format-List
Write-Host "Expected: NoAutoUpdate 0, AUOptions 3, NoAutoRebootWithLoggedOnUsers 1."
Write-Host "`nAll done. Now double-click start_both.bat. When you leave, close the RDP window with the X (do NOT sign out)." -ForegroundColor Green
