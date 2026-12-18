<#  Entwicklungsmodus: Backend mit Auto-Reload + Vite-Dev-Server (http://localhost:5173).  #>
$Root = Split-Path -Parent $PSScriptRoot
$env:CLIPFORGE_NO_BROWSER = "1"
# Windows-Zertifikatsspeicher nutzen (Virenscanner wie Norton prüfen HTTPS mit eigenem Zertifikat)
$env:UV_NATIVE_TLS = "1"
$env:UV_SYSTEM_CERTS = "1"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend'; uv run uvicorn clipforge.main:app --reload --port 8765"
Set-Location "$Root\frontend"
pnpm dev
