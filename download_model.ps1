$ErrorActionPreference = 'Stop'
$dest = Join-Path $PSScriptRoot 'assets\face_landmarker.task'
$download = "$dest.download"
$url = 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task'
$expected = '64184E229B263107BC2B804C6625DB1341FF2BB731874B0BCC2FE6544E0BC9FF'
if ((Test-Path -LiteralPath $dest) -and (Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -eq $expected) {
    Write-Output 'MediaPipe face model is already installed.'
    exit 0
}
Invoke-WebRequest -Uri $url -OutFile $download
if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ne $expected) {
    throw 'The downloaded model did not match the expected SHA-256.'
}
Move-Item -LiteralPath $download -Destination $dest -Force
Write-Output 'MediaPipe face model is ready.'
