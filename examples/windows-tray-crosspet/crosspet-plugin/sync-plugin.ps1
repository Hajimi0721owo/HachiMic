$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'hachimic-voice\plugin.js'
$folder = Join-Path $env:LOCALAPPDATA 'CrossPet\plugins\hachimic-voice'
$target = Join-Path $folder 'plugin.js'
$hash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
New-Item -ItemType Directory -Path $folder -Force | Out-Null
Copy-Item -LiteralPath $source -Destination $target -Force
if ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash -ne $hash) {
    throw "SHA-256 mismatch: $target"
}
Write-Host "PASS SHA-256 $hash"
