<#  ClipForge starten (öffnet http://127.0.0.1:8765 im Browser).  #>
$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path "$Root\frontend\dist\index.html")) {
  Write-Host "Frontend ist noch nicht gebaut – führe zuerst scripts\setup.ps1 aus." -ForegroundColor Yellow
  exit 1
}
Set-Location "$Root\backend"
uv run clipforge
