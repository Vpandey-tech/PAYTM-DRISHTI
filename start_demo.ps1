# Builds the page and starts Paytm Drishti.
#   .\start_demo.ps1          laptop only        http://127.0.0.1:8000
#   .\start_demo.ps1 -Phone   laptop + phone     (the phone pairing QR appears behind the "Phone" button)
param([switch]$Phone)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "Port 8000 is already in use. Stop the other server first (Ctrl+C in its window)." -ForegroundColor Red
    exit 1
}
npm run build
if ($LASTEXITCODE -ne 0) { exit 1 }
Write-Host "Open http://127.0.0.1:8000 in Chrome. Press Ctrl+C here to stop." -ForegroundColor Green
if ($Phone) { py -m backend --phone } else { py -m backend }
