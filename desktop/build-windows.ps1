# Construit l'app Windows (Clipdeck.exe + zip portable, + installeur si Inno Setup est présent).
# Rien n'est installé sur la machine : Python et les outils de build vont dans desktop\.toolchain
# (supprimable à tout moment). L'interface est compilée avec npm si présent, sinon via Docker.
#   powershell -ExecutionPolicy Bypass -File desktop\build-windows.ps1
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
# CLIPDECK_TOOLCHAIN : autre emplacement (chemin court) si le projet est dans un dossier tres profond
$tc = if ($env:CLIPDECK_TOOLCHAIN) { $env:CLIPDECK_TOOLCHAIN } else { Join-Path $here ".toolchain" }
$uv = Join-Path $tc "uv.exe"
New-Item -ItemType Directory -Force $tc | Out-Null

if (-not (Test-Path $uv)) {
  Write-Host "Telechargement de uv (gestionnaire Python autonome)..."
  $zip = Join-Path $tc "uv.zip"
  Invoke-WebRequest "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip" -OutFile $zip
  Expand-Archive $zip -DestinationPath $tc -Force
  Remove-Item $zip
}
$env:UV_PYTHON_INSTALL_DIR = Join-Path $tc "python"
$env:UV_CACHE_DIR = Join-Path $tc "cache"
$venv = Join-Path $tc "venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
  & $uv venv --python 3.12 --managed-python $venv
}
$py = Join-Path $venv "Scripts\python.exe"
& $uv pip install --python $py -r (Join-Path $here "requirements.txt")
& $py (Join-Path $here "build.py") @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py (Join-Path $here "smoke_test.py")
Write-Host ""
Write-Host "Termine : voir desktop\release\"
