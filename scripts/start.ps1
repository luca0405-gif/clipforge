<#  ClipForge starten (öffnet http://127.0.0.1:8765 im Browser).

    - Läuft ClipForge schon, wird nur der Browser geöffnet (kein zweiter Server, kein Update-Konflikt).
    - Wurde ClipForge aktualisiert, während der alte Server noch läuft, wird dieser zuerst beendet, damit die neue
      Version startet (sonst sperrt er clipforge.exe und uv kann nicht aktualisieren).
    - -NoBrowser: im Hintergrund starten, ohne Browser und ohne Rückfrage (z. B. aus dem LifeOS-Dashboard).
    - Schlägt der Start fehl, bleibt das Fenster offen und zeigt den Fehler.
#>
param([switch]$NoBrowser)
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$Url = "http://127.0.0.1:8765"
$Stamp = Join-Path $env:LOCALAPPDATA "ClipForge\running-version.txt"
$Restart = Join-Path $env:LOCALAPPDATA "ClipForge\restart-requested.txt"

function Show-Error([string]$msg) {
  try { $Host.UI.RawUI.WindowTitle = "ClipForge – Fehler" } catch {}
  Write-Host ""
  Write-Host $msg -ForegroundColor Red
  if ($NoBrowser) { exit 1 }
  try {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show($msg, "ClipForge startet nicht", "OK", "Error") | Out-Null
  } catch {}
  Read-Host "Enter zum Schließen"
  exit 1
}

function Test-ClipForge {
  try { return (Invoke-RestMethod "$Url/api/ping" -TimeoutSec 2).app -eq "clipforge" } catch { return $false }
}

if (-not (Test-Path "$Root\frontend\dist\index.html")) {
  Show-Error "Frontend ist noch nicht gebaut – führe zuerst scripts\setup.ps1 aus."
}

$Version = (git -C $Root rev-parse HEAD 2>$null)
if (Test-ClipForge) {
  $Running = if (Test-Path $Stamp) { Get-Content $Stamp -ErrorAction SilentlyContinue } else { "" }
  $Busy = @()
  # „| ForEach-Object“ entrollt das JSON-Array: PowerShell 5.1 zählt sonst eine leere Liste [] als 1 Eintrag
  try { $Busy = @(Invoke-RestMethod "$Url/api/jobs?active=true" -TimeoutSec 3 | ForEach-Object { $_ }) } catch {}
  if ($Version -and $Running -and $Running -ne $Version -and $Busy.Count -gt 0) {
    # Nicht mitten in einer Analyse oder einem Export neu starten
    Write-Host "Neue Version wartet – es läuft gerade eine Aufgabe. Nach dem Ende ClipForge erneut starten." -ForegroundColor Yellow
    if (-not $NoBrowser) { Start-Process $Url }
    Start-Sleep -Seconds 4
    exit 0
  }
  if ($Version -and $Running -and $Running -ne $Version) {
    New-Item -ItemType Directory -Force -Path (Split-Path $Restart) | Out-Null
    Set-Content -Path $Restart -Value (Get-Date).ToString("o")
    Write-Host "Neue Version gefunden – alter ClipForge-Server wird beendet …" -ForegroundColor Cyan
    Get-CimInstance Win32_Process -Filter "Name='clipforge.exe' OR Name='python.exe'" |
      Where-Object { $_.CommandLine -match "clipforge" -and ($_.ExecutablePath -like "$Root*" -or $_.CommandLine -like "*$Root*") } |
      ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    for ($i = 0; $i -lt 20 -and (Test-ClipForge); $i++) { Start-Sleep -Milliseconds 250 }
  } else {
    if (-not $NoBrowser) { Start-Process $Url }
    exit 0
  }
}

Set-Location "$Root\backend"
# Windows-Zertifikatsspeicher nutzen (Virenscanner wie Norton prüfen HTTPS mit eigenem Zertifikat)
$env:UV_NATIVE_TLS = "1"
if ($NoBrowser) { $env:CLIPFORGE_NO_BROWSER = "1" }
$env:UV_SYSTEM_CERTS = "1"
New-Item -ItemType Directory -Force -Path (Split-Path $Stamp) | Out-Null
if ($Version) { Set-Content -Path $Stamp -Value $Version }
uv run clipforge
if ($LASTEXITCODE -ne 0) {
  # Vom Update-Neustart beendet: kein Fehler, die neue Version läuft in einem anderen Fenster
  if (Test-Path $Restart) {
    $t = [datetime](Get-Content $Restart -ErrorAction SilentlyContinue)
    if ($t -and ((Get-Date) - $t).TotalMinutes -lt 2) { Remove-Item $Restart -ErrorAction SilentlyContinue; exit 0 }
  }
  Show-Error "ClipForge wurde mit Fehler beendet (Code $LASTEXITCODE). Die Meldung steht oben in diesem Fenster."
}
