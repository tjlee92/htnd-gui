# Builds dist\HTND-gui-v<version>-windows-amd64.exe from source: installs the pinned dependencies into a
# private .venv folder, runs the tests, then builds. Nothing is installed system-wide.
#
#   powershell -ExecutionPolicy Bypass -File build.ps1

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Invoke-Checked "py" @("-3.13", "-m", "venv", ".venv")
}
$python = ".venv\Scripts\python.exe"

Invoke-Checked $python @("-m", "pip", "install", "--quiet", "-r", "requirements.txt", "-r", "requirements-dev.txt")
Invoke-Checked $python @("-m", "pytest", "-q", "tests")
Invoke-Checked $python @("packaging\make_icon.py")
Invoke-Checked $python @("-m", "PyInstaller", "--noconfirm", "--clean", "packaging\htnd-gui.spec")

$version = (& $python -c "import sys; sys.path.insert(0, 'src'); import htnd_gui; print(htnd_gui.__version__)").Trim()
$name = "HTND-gui-v$version-windows-amd64.exe"
Move-Item -Force "dist\HTND-gui.exe" "dist\$name"
Write-Host "Built dist\$name"
