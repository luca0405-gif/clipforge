<#  ClipForge starten (öffnet http://127.0.0.1:8765 im Browser).  #>
$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path "$Root\frontend\dist\index.html")) {
  Write-Host "Frontend ist noch nicht gebaut – führe zuerst scripts\setup.ps1 aus." -ForegroundColor Yellow
  exit 1
}
Set-Location "$Root\backend"
# Windows-Zertifikatsspeicher nutzen (Virenscanner wie Norton prüfen HTTPS mit eigenem Zertifikat)
$env:UV_NATIVE_TLS = "1"
$env:UV_SYSTEM_CERTS = "1"
uv run clipforge
