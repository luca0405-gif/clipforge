<#
  ClipForge – Einrichtung unter Windows 10/11
  Prüft und installiert (per winget): uv, Node.js LTS, ffmpeg, Deno. Danach Backend- und Frontend-Abhängigkeiten.
  Aufruf:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1  [-Cuda] [-TwitchChat]
#>
param(
  [switch]$Cuda,        # NVIDIA-GPU-Bibliotheken für Whisper installieren
  [switch]$TwitchChat   # TwitchDownloaderCLI für Chat-Highlights herunterladen
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Need($cmd, $wingetId, $label) {
  if (Get-Command $cmd -ErrorAction SilentlyContinue) { Write-Host "✓ $label gefunden" -ForegroundColor Green; return }
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw "$label fehlt und winget ist nicht verfügbar. Bitte manuell installieren: $wingetId"
  }
  Write-Host "→ Installiere $label ($wingetId) …" -ForegroundColor Cyan
  winget install --id $wingetId -e --accept-source-agreements --accept-package-agreements
  $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
}

Need "uv" "astral-sh.uv" "uv (Python-Manager)"
Need "node" "OpenJS.NodeJS.LTS" "Node.js"
Need "ffmpeg" "Gyan.FFmpeg" "ffmpeg"
Need "deno" "DenoLand.Deno" "Deno (JS-Runtime für YouTube in yt-dlp)"

# Windows-Zertifikatsspeicher nutzen (Virenscanner wie Norton prüfen HTTPS mit eigenem Zertifikat)
$env:UV_NATIVE_TLS = "1"
$env:UV_SYSTEM_CERTS = "1"
Write-Host "→ Backend-Abhängigkeiten (Python 3.12) …" -ForegroundColor Cyan
Push-Location "$Root\backend"
$extras = @("--extra", "faces")
if ($Cuda) { $extras += @("--extra", "cuda") }
uv sync --python 3.12 @extras
Pop-Location

Write-Host "→ Frontend bauen …" -ForegroundColor Cyan
Push-Location "$Root\frontend"
if (Get-Command corepack -ErrorAction SilentlyContinue) { try { corepack enable } catch { } }  # Node 25+ bringt corepack nicht mehr mit
if (Get-Command pnpm -ErrorAction SilentlyContinue) { pnpm install --frozen-lockfile; pnpm build } else { npx --yes pnpm@10 install --frozen-lockfile; npx --yes pnpm@10 build }
Pop-Location

if ($TwitchChat) {
  $tools = "$Root\tools"
  New-Item -ItemType Directory -Force -Path $tools | Out-Null
  Write-Host "→ Lade TwitchDownloaderCLI (lay295/TwitchDownloader, MIT) …" -ForegroundColor Cyan
  $rel = Invoke-RestMethod "https://api.github.com/repos/lay295/TwitchDownloader/releases/latest"
  $asset = $rel.assets | Where-Object { $_.name -match "CLI.*Windows-x64\.zip$" } | Select-Object -First 1
  if ($asset) {
    $zip = "$tools\tdcli.zip"
    Invoke-WebRequest $asset.browser_download_url -OutFile $zip
    Expand-Archive $zip -DestinationPath "$tools\TwitchDownloader" -Force
    Remove-Item $zip
    $exe = Get-ChildItem "$tools\TwitchDownloader" -Recurse -Filter "TwitchDownloaderCLI.exe" | Select-Object -First 1
    $settingsDir = Join-Path $HOME "ClipForge"
    New-Item -ItemType Directory -Force -Path $settingsDir | Out-Null
    $settingsFile = Join-Path $settingsDir "settings.json"
    $s = if (Test-Path $settingsFile) { Get-Content $settingsFile -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
    $s | Add-Member -NotePropertyName twitch_downloader_path -NotePropertyValue $exe.FullName -Force
    $s | ConvertTo-Json | Set-Content $settingsFile -Encoding UTF8
    Write-Host "✓ TwitchDownloaderCLI: $($exe.FullName)" -ForegroundColor Green
  } else { Write-Warning "Kein passendes Release-Asset gefunden – bitte manuell laden." }
}

Write-Host "`nFertig. Starten mit:  .\scripts\start.ps1" -ForegroundColor Green
