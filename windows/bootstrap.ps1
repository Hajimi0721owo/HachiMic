# Post-consent uv bootstrap for Windows PowerShell 5.1.
# Preserves original download sources, size/SHA-256 verification, wheel entry extraction, and structured stage reporting.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$step = 'paths'

function Get-FileSha256([string]$filePath) {
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [System.IO.File]::OpenRead($filePath)
        try {
            return [System.BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
        } finally {
            $stream.Dispose()
        }
    } finally {
        $hasher.Dispose()
    }
}

try {
    $sourceRoot = [System.IO.Path]::GetFullPath($env:VS_ROOT)
    $targetHome = [System.IO.Path]::GetFullPath($env:VOICE_HOME)
    $step = 'custom-source'
    $wheelVarNames = @(
        'UV_INDEX', 'UV_DEFAULT_INDEX', 'UV_INDEX_URL', 'UV_EXTRA_INDEX_URL',
        'UV_FIND_LINKS', 'UV_PYTHON_INSTALL_MIRROR', 'UV_PYPI_INDEX_URL', 'UV_CONFIG_FILE',
        'PIP_INDEX_URL', 'PIP_EXTRA_INDEX_URL', 'PIP_FIND_LINKS', 'PIP_CONFIG_FILE'
    )
    $activeWheelVars = @(
        $wheelVarNames | Where-Object {
            $rawVal = [System.Environment]::GetEnvironmentVariable($_)
            $rawVal -and $rawVal.Trim()
        }
    )
    if ($activeWheelVars.Count -gt 0) {
        throw [System.InvalidOperationException]::new('custom-source')
    }
    $step = 'architecture'
    $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($arch -ne 'AMD64') {
        throw [System.InvalidOperationException]::new('architecture')
    }
    $step = 'windows-build'
    $buildNumber = [int][System.Environment]::OSVersion.Version.Build
    if (($buildNumber -ne 19045) -and ($buildNumber -lt 22000)) {
        throw [System.InvalidOperationException]::new('platform')
    }
    $step = 'create-tools'
    $toolsDir = [System.IO.Path]::Combine($targetHome, 'tools')
    [void][System.IO.Directory]::CreateDirectory($toolsDir)
    $step = 'write-test'
    $probeFile = [System.IO.Path]::Combine($toolsDir, [System.IO.Path]::GetRandomFileName())
    [System.IO.File]::WriteAllText($probeFile, 'ok')
    [System.IO.File]::Delete($probeFile)
    if ($env:VS_UV) {
        exit 0
    }
    $step = 'read-catalog'
    $catalogPath = [System.IO.Path]::Combine($sourceRoot, 'studio\catalog.json')
    $catalog = [System.IO.File]::ReadAllText($catalogPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
    $uvSpec = $catalog.uv
    $destPath = [System.IO.Path]::Combine($toolsDir, 'uv.exe')
    $zipPath = [System.IO.Path]::Combine($toolsDir, 'uv.whl.part')
    $step = 'download-uv'
    $curlPath = [System.IO.Path]::Combine($env:SystemRoot, 'System32\curl.exe')
    if ([System.IO.File]::Exists($curlPath)) {
        & $curlPath -q --proto '=https' --fail --silent --location --retry 2 --max-time 180 --output $zipPath $uvSpec.url
        if ($LASTEXITCODE -ne 0) {
            $step = 'download-uv-curl-' + $LASTEXITCODE
            throw [System.IO.IOException]::new('network')
        }
    } else {
        Invoke-WebRequest -UseBasicParsing -Uri $uvSpec.url -OutFile $zipPath
    }
    $step = 'verify-size'
    if ([System.IO.FileInfo]::new($zipPath).Length -ne [int64]$uvSpec.size) {
        throw [System.IO.InvalidDataException]::new('size')
    }
    $step = 'verify-sha256'
    if ((Get-FileSha256 $zipPath) -ne ([string]$uvSpec.sha256).ToLowerInvariant()) {
        throw [System.IO.InvalidDataException]::new('checksum')
    }
    $step = 'load-zip'
    Add-Type -AssemblyName System.IO.Compression
    $step = 'load-zip-filesystem'
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $step = 'open-wheel'
    $archive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
    try {
        $step = 'find-uv'
        $entry = $archive.GetEntry('uv-' + $uvSpec.version + '.data/scripts/uv.exe')
        if (-not $entry) {
            throw [System.IO.FileNotFoundException]::new('entry')
        }
        $step = 'extract-uv'
        $partPath = $destPath + '.part'
        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $partPath, $true)
        $step = 'activate-uv'
        [System.IO.File]::Move($partPath, $destPath)
    } finally {
        $archive.Dispose()
    }
    $step = 'remove-wheel'
    [System.IO.File]::Delete($zipPath)
    exit 0
} catch {
    $failure = $_.Exception.GetBaseException()
    $payload = [ordered]@{
        error = 'Windows setup failed'
        stage = $step
        kind = $failure.GetType().Name
        hresult = $failure.HResult
        line = $_.InvocationInfo.ScriptLineNumber
        column = $_.InvocationInfo.OffsetInLine
    }
    ConvertTo-Json -InputObject $payload -Compress
    exit 1
}

exit 1
