<#  LifeOS-Dashboard starten und im Browser öffnen (Ziel der Desktop-Verknüpfung).

    - Läuft das Dashboard schon, wird nur der Browser geöffnet.
    - Sonst wird der Startbefehl aus lifeos-start.json ausgeführt und gewartet, bis das Dashboard antwortet.
    - ClipForge muss nicht extra gestartet werden, das geht im Dashboard mit einem Knopf.
#>
$ErrorActionPreference = "Stop"

function Show-Error([string]$msg) {
  Add-Type -AssemblyName System.Windows.Forms
  [System.Windows.Forms.MessageBox]::Show($msg, "LifeOS startet nicht", "OK", "Error") | Out-Null
  exit 1
}

function Test-LifeOS([string]$url) {
  # Jede HTTP-Antwort zählt, auch eine Fehlerseite: Der Server läuft dann
  try { Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2 | Out-Null; return $true }
  catch { return [bool]$_.Exception.Response }
}

$File = Join-Path $PSScriptRoot "lifeos-start.json"
if (-not (Test-Path $File)) { Show-Error "Die Datei lifeos-start.json fehlt. Vorlage: lifeos-start.beispiel.json" }
try { $Config = Get-Content $File -Raw -Encoding UTF8 | ConvertFrom-Json } catch { Show-Error "lifeos-start.json ist nicht lesbar: $_" }

if (-not (Test-LifeOS $Config.adresse)) {
  $Log = Join-Path $env:LOCALAPPDATA "LifeOS"
  New-Item -ItemType Directory -Force -Path $Log | Out-Null
  $Log = Join-Path $Log "start.log"
  try {
    $Server = Start-Process -FilePath $Config.programm -ArgumentList $Config.argumente -WorkingDirectory $Config.ordner `
      -WindowStyle Hidden -RedirectStandardError $Log -PassThru
  } catch { Show-Error "Der Startbefehl lässt sich nicht ausführen: $_" }
  $End = (Get-Date).AddSeconds(60)
  while (-not (Test-LifeOS $Config.adresse)) {
    if ($Server.HasExited -and $Server.ExitCode -ne 0) { Show-Error "Das Dashboard wurde mit einem Fehler beendet. Details: $Log" }
    if ((Get-Date) -gt $End) { Show-Error "Das Dashboard antwortet nach 60 Sekunden noch nicht. Details: $Log" }
    Start-Sleep -Milliseconds 500
  }
}
Start-Process $Config.adresse
