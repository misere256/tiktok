# Demarre Clipdeck (Windows). Detecte l'IP du PC sur le reseau local pour l'envoi sur mobile.
#   .\start.ps1            demarre
#   .\start.ps1 -Build     reconstruit puis demarre (apres une mise a jour du code)
param([switch]$Build)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$cfg = Get-NetIPConfiguration |
  Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" -and $_.InterfaceAlias -notmatch "vEthernet|WSL|Docker|VirtualBox|VMware" } |
  Select-Object -First 1
$env:CLIPDECK_LAN_IP = if ($cfg) { $cfg.IPv4Address[0].IPAddress } else { "" }

if ($Build) { docker compose up -d --build } else { docker compose up -d }
Write-Host ""
Write-Host "Clipdeck : http://localhost:8765"
if ($env:CLIPDECK_LAN_IP) { Write-Host "IP locale pour l'envoi sur mobile : $env:CLIPDECK_LAN_IP" }
else { Write-Host "IP locale non detectee : elle pourra etre saisie dans l'app." }
