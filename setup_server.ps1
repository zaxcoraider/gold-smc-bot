# One-time setup of the gold bot on a fresh Windows server (or PC).
# Run in PowerShell:
#   iwr https://raw.githubusercontent.com/zaxcoraider/gold-smc-bot/main/setup_server.ps1 -UseBasicParsing | iex
# Installs Git, Python 3.14 and Exness MetaTrader 5, downloads the bot to C:\gold-bot and its Python packages.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # much faster downloads
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$tmp = Join-Path $env:TEMP "goldbot-setup"
New-Item -ItemType Directory -Force $tmp | Out-Null
function Step($text) { Write-Host "`n=== $text" -ForegroundColor Cyan }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User")
}

Step "1/5 Git"
$git = "C:\Program Files\Git\cmd\git.exe"
if (Test-Path $git) { Write-Host "already installed" } else {
    $rel = Invoke-RestMethod -UseBasicParsing "https://api.github.com/repos/git-for-windows/git/releases/latest"
    $url = ($rel.assets | Where-Object { $_.name -like "*-64-bit.exe" } | Select-Object -First 1).browser_download_url
    Write-Host "downloading $url"
    Invoke-WebRequest -UseBasicParsing $url -OutFile "$tmp\git-setup.exe"
    Start-Process "$tmp\git-setup.exe" -ArgumentList "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES" -Wait
    Write-Host "installed"
}

Step "2/5 Python 3.14 (64-bit)"
$py = "C:\Program Files\Python314\python.exe"
if (Test-Path $py) { Write-Host "already installed" } else {
    Invoke-WebRequest -UseBasicParsing "https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe" -OutFile "$tmp\python-setup.exe"
    Start-Process "$tmp\python-setup.exe" -ArgumentList "/quiet", "InstallAllUsers=1", "PrependPath=1", "Include_test=0" -Wait
    Write-Host "installed"
}
Refresh-Path

Step "3/5 Exness MetaTrader 5"
$mt5 = Get-ChildItem "C:\Program Files" -Filter terminal64.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if ($mt5) { Write-Host "already installed: $($mt5.FullName)" } else {
    Invoke-WebRequest -UseBasicParsing "https://download.mql5.com/cdn/web/exness.technologies.ltd/mt5/exness5setup.exe" -OutFile "$tmp\exness5setup.exe"
    Write-Host "An installer window opens: click Next / Finish. MT5 starts by itself when done." -ForegroundColor Yellow
    Start-Process "$tmp\exness5setup.exe" -Wait
}

Step "4/5 Bot code -> C:\gold-bot"
if (Test-Path "C:\gold-bot\.git") {
    & $git -C "C:\gold-bot" pull
} else {
    & $git clone "https://github.com/zaxcoraider/gold-smc-bot.git" "C:\gold-bot"
}

Step "5/5 Python packages"
& $py -m pip install --upgrade pip --quiet
& $py -m pip install -r "C:\gold-bot\requirements.txt"

Write-Host "`nSETUP DONE." -ForegroundColor Green
Write-Host @"
Next, in MetaTrader 5:
  1. File > Login to Trade Account: your DEMO account, tick 'Save password'.
  2. Click 'Algo Trading' at the top so it turns green.
Then in this PowerShell window:
  cd C:\gold-bot
  .\test_trade.bat      (proves it can buy and sell)
  .\start_both.bat      (starts the M5 and M1 bots)
"@
Set-Location "C:\gold-bot"
