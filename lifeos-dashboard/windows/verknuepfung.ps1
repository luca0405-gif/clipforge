<#  Legt das LifeOS-Symbol auf den Desktop und ins Startmenü. Mehrfaches Ausführen erneuert die Verknüpfungen nur.  #>
$ErrorActionPreference = "Stop"
if (-not (Test-Path (Join-Path $PSScriptRoot "lifeos-start.json"))) {
  throw "Zuerst lifeos-start.json anlegen (Vorlage: lifeos-start.beispiel.json)."
}
$Shell = New-Object -ComObject WScript.Shell
foreach ($Place in "Desktop", "Programs") {
  # GetFolderPath findet den Desktop auch, wenn OneDrive ihn verschoben hat
  $Link = $Shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($Place)) "LifeOS.lnk"))
  $Link.TargetPath = "powershell.exe"
  $Link.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $PSScriptRoot 'start-lifeos.ps1')`""
  $Link.WorkingDirectory = $PSScriptRoot
  $Link.IconLocation = "$(Join-Path $PSScriptRoot 'lifeos.ico'),0"
  $Link.WindowStyle = 7
  $Link.Description = "LifeOS-Dashboard öffnen"
  $Link.Save()
}
Write-Host "LifeOS liegt jetzt auf dem Desktop und im Startmenü."
