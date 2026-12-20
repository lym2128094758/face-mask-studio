[CmdletBinding()]
param([string]$OutputDirectory = (Join-Path $PSScriptRoot 'dist'))

$ErrorActionPreference = 'Stop'
$projectDir = $PSScriptRoot
$python = (Get-Command python -ErrorAction Stop).Source
$buildCache = Join-Path $env:TEMP 'FaceMaskStudio-build'
$assetDir = Join-Path $projectDir 'assets'
if (-not (Test-Path -LiteralPath (Join-Path $assetDir 'face_landmarker.task'))) {
    throw 'Run download_model.ps1 before building.'
}
& $python -m PyInstaller --noconfirm --onedir --windowed --name FaceMaskStudio --icon "$assetDir\studio.ico" --add-data "$assetDir;assets" --collect-binaries mediapipe --collect-data mediapipe --collect-submodules glcontext --workpath "$buildCache\work" --specpath "$buildCache\spec" --distpath $OutputDirectory "$projectDir\app.py"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Copy-Item -LiteralPath (Join-Path $projectDir 'README.md') -Destination (Join-Path $OutputDirectory 'FaceMaskStudio\使用说明.md')
