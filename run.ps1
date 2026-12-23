# Runs the app from source. Everything it creates goes in dev-home\ next to this file, never in a real folder.
#
#   powershell -ExecutionPolicy Bypass -File run.ps1
$env:PYTHONPATH = Join-Path $PSScriptRoot "src"
& (Join-Path $PSScriptRoot ".venv\Scripts\python.exe") -m htnd_gui
