# Read-only Windows PowerShell 5.1 preflight when the Python runtime does not yet exist.
# Mirrors studio/models.py model discovery, dual budgets, sanitized source checks, and human/JSON reports.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$script:sha256Cache = @{}

function Join-ChildPath([string]$basePath, [string]$childPath) {
    return [System.IO.Path]::Combine($basePath, $childPath)
}

function Read-Utf8Text([string]$filePath) {
    return [System.IO.File]::ReadAllText($filePath, [System.Text.Encoding]::UTF8)
}

function Find-ExecutableCommand([string]$commandName) {
    return (Get-Command $commandName -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1)
}

function Get-ObjectProperty($inputObject, [string]$propertyName) {
    if ($null -eq $inputObject) {
        return $null
    }
    $prop = $inputObject.PSObject.Properties[$propertyName]
    if ($null -ne $prop) {
        return $prop.Value
    }
    return $null
}

function Test-ObjectProperty($inputObject, [string]$propertyName) {
    if ($null -eq $inputObject) {
        return $false
    }
    return ($null -ne $inputObject.PSObject.Properties[$propertyName])
}

function Get-ActiveEnvNames([string[]]$variableNames) {
    $active = [System.Collections.Generic.List[string]]::new()
    foreach ($varName in $variableNames) {
        $rawValue = [System.Environment]::GetEnvironmentVariable($varName)
        if ($rawValue -and $rawValue.Trim()) {
            $active.Add($varName)
        }
    }
    return $active.ToArray()
}

function Get-UserHomeDirectory() {
    if ($env:USERPROFILE -and $env:USERPROFILE.Trim()) {
        return $env:USERPROFILE.Trim()
    }
    return [System.Environment]::GetFolderPath('UserProfile')
}

function Expand-UserPath([string]$rawPath) {
    if ([string]::IsNullOrWhiteSpace($rawPath)) {
        return $null
    }
    $trimmed = $rawPath.Trim()
    $userDir = Get-UserHomeDirectory
    if ($trimmed -eq '~') {
        return $userDir
    }
    if ($trimmed.StartsWith('~\') -or $trimmed.StartsWith('~/')) {
        return (Join-ChildPath $userDir $trimmed.Substring(2))
    }
    return $trimmed
}

function Format-CanonicalDirectory([string]$rawDir) {
    $expanded = Expand-UserPath $rawDir
    if (-not $expanded) {
        return $null
    }
    try {
        $fullDir = [System.IO.Path]::GetFullPath($expanded)
        $rootDir = [System.IO.Path]::GetPathRoot($fullDir)
        if ($fullDir.Equals($rootDir, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $rootDir
        }
        return $fullDir.TrimEnd('\', '/')
    } catch {
        return $null
    }
}

function Test-LegacyVoiceHome([string]$legacyDir) {
    if ((-not $legacyDir) -or (-not [System.IO.Directory]::Exists($legacyDir))) {
        return $false
    }
    $markers = @(
        'tools\cli\Scripts\python.exe',
        'runtimes\cpu\Scripts\python.exe',
        'runtimes\cu128\Scripts\python.exe',
        'runtime\bin\python',
        'tools\python\bin\python3.12',
        'preset.local.json'
    )
    foreach ($rel in $markers) {
        if ([System.IO.File]::Exists((Join-ChildPath $legacyDir $rel))) {
            return $true
        }
    }
    $voicesDir = Join-ChildPath $legacyDir 'voices'
    $takesDir = Join-ChildPath $legacyDir 'takes'
    $hasVoices = [System.IO.Directory]::Exists($voicesDir)
    $hasTakes = [System.IO.Directory]::Exists($takesDir)
    if ($hasVoices -and $hasTakes) {
        return $true
    }
    if ($hasVoices) {
        try {
            foreach ($voiceFile in [System.IO.Directory]::GetFiles($voicesDir, '*.voice')) {
                if ($voiceFile -like '*.voice') {
                    return $true
                }
            }
        } catch {
        }
    }
    if ($hasTakes) {
        try {
            foreach ($takeMeta in [System.IO.Directory]::GetFiles($takesDir, '*.json')) {
                if ($takeMeta -like '*.json') {
                    $wavFile = $takeMeta.Substring(0, $takeMeta.Length - 5) + '.wav'
                    if ([System.IO.File]::Exists($wavFile)) {
                        return $true
                    }
                }
            }
        } catch {
        }
    }
    $settingsFile = Join-ChildPath $legacyDir 'settings.json'
    $fileInfo = [System.IO.FileInfo]::new($settingsFile)
    if ($fileInfo.Exists -and (-not ($fileInfo.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) -and ($fileInfo.Length -le 65536)) {
        try {
            $parsed = (Read-Utf8Text $settingsFile) | ConvertFrom-Json
            if ($parsed -is [pscustomobject]) {
                foreach ($keyName in @('tts', 'tts06', 'asr', 'kimi')) {
                    $val = Get-ObjectProperty $parsed $keyName
                    if (($val -is [string]) -and $val.Trim()) {
                        return $true
                    }
                }
                $withAsrVal = Get-ObjectProperty $parsed 'with_asr'
                if ($withAsrVal -is [bool]) {
                    return $true
                }
                $profileVal = Get-ObjectProperty $parsed 'profile'
                if (($profileVal -is [string]) -and (@('cpu-06', 'cuda-06', 'cuda-17') -ccontains $profileVal)) {
                    return $true
                }
            }
        } catch {
        }
    }
    return $false
}

function Get-FileSha256([string]$filePath) {
    if ($script:sha256Cache.ContainsKey($filePath)) {
        return $script:sha256Cache[$filePath]
    }
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [System.IO.File]::OpenRead($filePath)
        try {
            $digest = [System.BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
            $script:sha256Cache[$filePath] = $digest
            return $digest
        } finally {
            $stream.Dispose()
        }
    } finally {
        $hasher.Dispose()
    }
}

function Get-SnapshotDirectories([string]$snapshotsRoot, [string]$revision) {
    $results = [System.Collections.Generic.List[string]]::new()
    if ((-not $snapshotsRoot) -or (-not (Test-Path -LiteralPath $snapshotsRoot -PathType Container))) {
        return $results.ToArray()
    }
    if ($revision) {
        $pinnedDir = Join-ChildPath $snapshotsRoot $revision
        if (Test-Path -LiteralPath $pinnedDir -PathType Container) {
            $results.Add($pinnedDir)
        }
    }
    $children = @(Get-ChildItem -LiteralPath $snapshotsRoot -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending)
    foreach ($child in $children) {
        $results.Add($child.FullName)
    }
    return $results.ToArray()
}

function Get-ModelScopeDirectories([string]$repo, [string]$revision) {
    $dashedRepo = $repo.Replace('/', '--')
    $escapedRepo = $repo.Replace('.', '___')
    $repoNames = if ($escapedRepo -eq $repo) { @($repo) } else { @($escapedRepo, $repo) }
    $rawCache = $env:MODELSCOPE_CACHE
    if ($rawCache -and $rawCache.Trim()) {
        $msBase = Expand-UserPath $rawCache
        $msHub = Join-ChildPath $msBase 'hub'
        $snapshotRoots = @(
            (Join-ChildPath (Join-ChildPath $msBase 'models') ($dashedRepo + '\snapshots')),
            (Join-ChildPath (Join-ChildPath $msHub 'models') ($dashedRepo + '\snapshots'))
        )
        $prefixes = @(
            (Join-ChildPath $msBase 'models'),
            $msBase,
            (Join-ChildPath $msHub 'models'),
            $msHub
        )
    } else {
        $msBase = Join-ChildPath (Get-UserHomeDirectory) '.cache\modelscope'
        $msHub = Join-ChildPath $msBase 'hub'
        $snapshotRoots = @(
            (Join-ChildPath (Join-ChildPath $msBase 'models') ($dashedRepo + '\snapshots')),
            (Join-ChildPath (Join-ChildPath $msHub 'models') ($dashedRepo + '\snapshots'))
        )
        $prefixes = @(
            (Join-ChildPath $msHub 'models'),
            $msHub,
            (Join-ChildPath $msBase 'models')
        )
    }
    $results = [System.Collections.Generic.List[string]]::new()
    foreach ($snapRoot in $snapshotRoots) {
        foreach ($snapDir in @(Get-SnapshotDirectories $snapRoot $revision)) {
            $results.Add($snapDir)
        }
    }
    foreach ($prefix in $prefixes) {
        foreach ($repoName in $repoNames) {
            $results.Add((Join-ChildPath $prefix ($repoName.Replace('/', '\'))))
        }
    }
    return $results.ToArray()
}

function Get-CandidateDirectories([string]$kind, $settingsObj, $catalogObj, [string]$voiceHome, [string]$hfHubDir) {
    $rawCandidates = [System.Collections.Generic.List[string]]::new()
    $preferred = Get-ObjectProperty $settingsObj $kind
    if (($preferred -is [string]) -and $preferred.Trim()) {
        $rawCandidates.Add($preferred)
    }
    $overrideRaw = if ($kind -eq 'asr') { $env:VOICE_ASR_DIR } else { $env:VOICE_TTS_DIR }
    if ($overrideRaw -and $overrideRaw.Trim()) {
        $rawCandidates.Add($overrideRaw)
    }
    $rawCandidates.Add((Join-ChildPath $voiceHome ('models\' + $kind)))
    $modelMeta = Get-ObjectProperty $catalogObj.models $kind
    $repo = [string]$modelMeta.repo
    $revision = [string]$modelMeta.revision
    $hfSnapshots = Join-ChildPath $hfHubDir ('models--' + $repo.Replace('/', '--') + '\snapshots')
    foreach ($hfDir in @(Get-SnapshotDirectories $hfSnapshots $revision)) {
        $rawCandidates.Add($hfDir)
    }
    foreach ($msDir in @(Get-ModelScopeDirectories $repo $revision)) {
        $rawCandidates.Add($msDir)
    }
    $uniqueDirs = [System.Collections.Generic.List[string]]::new()
    $seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($rawDir in $rawCandidates) {
        $canonical = Format-CanonicalDirectory $rawDir
        if ($canonical -and $seen.Add($canonical)) {
            $uniqueDirs.Add($canonical)
        }
    }
    return $uniqueDirs.ToArray()
}

function Get-ComponentInventory {
    param(
        [string]$kind,
        $settingsObj,
        $catalogObj,
        $manifestObj,
        [string]$voiceHome,
        [string]$hfHubDir,
        [bool]$verifyHashes,
        [bool]$withAsr
    )
    $managedDir = Format-CanonicalDirectory (Join-ChildPath $voiceHome ('models\' + $kind))
    $allDirs = [System.Collections.Generic.List[string]]::new()
    $seenDirs = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($primaryDir in @(Get-CandidateDirectories $kind $settingsObj $catalogObj $voiceHome $hfHubDir)) {
        if ($seenDirs.Add($primaryDir)) {
            $allDirs.Add($primaryDir)
        }
    }
    if (($kind -eq 'tts') -or ($kind -eq 'tts06')) {
        $relatedKind = if ($kind -eq 'tts06') { 'tts' } else { 'tts06' }
        foreach ($relatedDir in @(Get-CandidateDirectories $relatedKind $settingsObj $catalogObj $voiceHome $hfHubDir)) {
            if ($seenDirs.Add($relatedDir)) {
                $allDirs.Add($relatedDir)
            }
        }
    }
    $fileSpecs = Get-ObjectProperty $manifestObj $kind
    $fileNames = @($fileSpecs.PSObject.Properties.Name)
    $matchedOrigins = @{}
    $completeFolder = $null
    foreach ($candidateDir in $allDirs) {
        $validFiles = @{}
        foreach ($relName in $fileNames) {
            $spec = Get-ObjectProperty $fileSpecs $relName
            $candidateFile = Join-ChildPath $candidateDir ($relName.Replace('/', '\'))
            if (-not [System.IO.File]::Exists($candidateFile)) {
                continue
            }
            if ([System.IO.FileInfo]::new($candidateFile).Length -ne [int64]$spec.size) {
                continue
            }
            if ($verifyHashes -and ((Get-FileSha256 $candidateFile) -ne ([string]$spec.sha256).ToLowerInvariant())) {
                continue
            }
            $validFiles[$relName] = $candidateDir
        }
        if ($validFiles.Count -eq $fileNames.Count) {
            $completeFolder = $candidateDir
            break
        }
        $isManagedCandidate = $candidateDir.Equals($managedDir, [System.StringComparison]::OrdinalIgnoreCase)
        foreach ($matchedName in $validFiles.Keys) {
            if ((-not $matchedOrigins.ContainsKey($matchedName)) -or $isManagedCandidate) {
                $matchedOrigins[$matchedName] = $candidateDir
            }
        }
    }
    $totalBytes = [int64]0
    $downloadBytes = [int64]0
    $copyBytes = [int64]0
    $replacedBytes = [int64]0
    foreach ($relName in $fileNames) {
        $spec = Get-ObjectProperty $fileSpecs $relName
        $expectedSize = [int64]$spec.size
        $totalBytes += $expectedSize
        if ($null -ne $completeFolder) {
            continue
        }
        $targetFile = Join-ChildPath $managedDir ($relName.Replace('/', '\'))
        $originDir = if ($matchedOrigins.ContainsKey($relName)) { [string]$matchedOrigins[$relName] } else { $null }
        if ($originDir -and $originDir.Equals($managedDir, [System.StringComparison]::OrdinalIgnoreCase)) {
            continue
        }
        if ($originDir) {
            $copyBytes += $expectedSize
        } else {
            $partInfo = [System.IO.FileInfo]::new(($targetFile + '.part'))
            $resumeOffset = if ($partInfo.Exists -and ($partInfo.Length -lt $expectedSize)) { [int64]$partInfo.Length } else { [int64]0 }
            $downloadBytes += ($expectedSize - $resumeOffset)
        }
        if ([System.IO.File]::Exists($targetFile)) {
            $replacedBytes += [int64][System.IO.FileInfo]::new($targetFile).Length
        }
    }
    $sourceKind = if ($null -eq $completeFolder) {
        'missing'
    } elseif ($completeFolder.Equals($managedDir, [System.StringComparison]::OrdinalIgnoreCase)) {
        'managed'
    } else {
        'external'
    }
    $modelMeta = Get-ObjectProperty $catalogObj.models $kind
    $isOptional = ($kind -eq 'asr')
    $isReady = ($null -ne $completeFolder)
    return [ordered]@{
        id = $kind
        label = [string]$modelMeta.label
        optional = [bool]$isOptional
        selected = [bool]((-not $isOptional) -or $withAsr)
        ready = [bool]$isReady
        verified = [bool]($isReady -and $verifyHashes)
        source = $sourceKind
        total_bytes = [int64]$totalBytes
        download_bytes = [int64]$downloadBytes
        copy_bytes = [int64]$copyBytes
        extra_disk_bytes = [int64]($downloadBytes + $copyBytes)
        replaced_bytes = [int64]$replacedBytes
        repo = [string]$modelMeta.repo
        revision = [string]$modelMeta.revision
    }
}

function New-OptionBudget {
    param(
        [bool]$withAsr,
        [string[]]$modelIds,
        [int64]$modelDownloadBytes,
        [int64]$modelDiskBytes,
        [int64]$packageBytes,
        $catalogObj
    )
    $multiplier = [int64]$catalogObj.windows_runtime.package_multiplier
    $baseReserve = [int64]$catalogObj.windows_runtime.base_bytes
    $reserveBytes = ($multiplier * $packageBytes) + $baseReserve
    $diskMargin = [int64]$catalogObj.disk_margin_bytes
    return [ordered]@{
        with_asr = [bool]$withAsr
        models = @($modelIds)
        runtime_ready = $false
        package_bytes = [int64]$packageBytes
        runtime_reserve_bytes = [int64]$reserveBytes
        tool_download_bytes = [int64]0
        model_download_bytes = [int64]$modelDownloadBytes
        model_disk_bytes = [int64]$modelDiskBytes
        estimated_download_bytes = [int64]($modelDownloadBytes + $packageBytes)
        recommended_free_bytes = [int64]($modelDiskBytes + $reserveBytes + $diskMargin)
    }
}

function Get-MachineSummary() {
    $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    $buildNumber = [int][System.Environment]::OSVersion.Version.Build
    $isSupported = ($arch -eq 'AMD64') -and (($buildNumber -eq 19045) -or ($buildNumber -ge 22000))
    $summary = [ordered]@{
        platform = 'Windows'
        arch = $arch
        build = $buildNumber
        supported = [bool]$isSupported
        experimental = $isSupported -and ($buildNumber -eq 19045)
        recommended = 'cpu-06'
        gpu = $null
    }
    try {
        $computerSystem = Get-CimInstance -ClassName Win32_ComputerSystem -OperationTimeoutSec 5 -ErrorAction Stop
        if ($null -ne $computerSystem.TotalPhysicalMemory) {
            $summary['memory_bytes'] = [int64]$computerSystem.TotalPhysicalMemory
        }
    } catch {
        # Keep preflight running when WMI/CIM is restricted.
    }
    $nvidiaSmi = Find-ExecutableCommand 'nvidia-smi.exe'
    if ($null -ne $nvidiaSmi) {
        try {
            $previousPreference = $ErrorActionPreference
            $ErrorActionPreference = 'Continue'
            try {
                $gpuOutput = @(& $nvidiaSmi.Source '--query-gpu=driver_version,memory.total,memory.free' '--format=csv,noheader,nounits' '--id=0' 2>$null)
            } finally {
                $ErrorActionPreference = $previousPreference
            }
            $firstLine = if ($gpuOutput.Count -gt 0) { [string]$gpuOutput[0] } else { '' }
            if ($firstLine -match '^([0-9.]+),\s*(\d+),\s*(\d+)') {
                $totalMib = [int]$Matches[2]
                $freeMib = [int]$Matches[3]
                $summary['gpu'] = [ordered]@{
                    driver = [string]$Matches[1]
                    total_mib = $totalMib
                    free_mib = $freeMib
                }
                if (-not $summary.experimental) {
                    $summary['recommended'] = if ($totalMib -ge 7500) { 'cuda-17' } else { 'cuda-06' }
                }
            }
        } catch {
            # Fall back to cpu-06 when GPU inspection fails.
        }
    }
    return $summary
}

function Get-SourceSummary($catalogObj, [string]$voiceHome, [string]$backendName, $ttsComponent, $asrComponent) {
    $wheelVarNames = @(
        'UV_INDEX', 'UV_DEFAULT_INDEX', 'UV_INDEX_URL', 'UV_EXTRA_INDEX_URL',
        'UV_FIND_LINKS', 'UV_PYTHON_INSTALL_MIRROR', 'UV_PYPI_INDEX_URL', 'UV_CONFIG_FILE',
        'PIP_INDEX_URL', 'PIP_EXTRA_INDEX_URL', 'PIP_FIND_LINKS', 'PIP_CONFIG_FILE'
    )
    $modelVarNames = @('HF_ENDPOINT', 'MODELSCOPE_DOMAIN')
    $wheelEnvVars = @(Get-ActiveEnvNames $wheelVarNames)
    $modelEnvVars = @(Get-ActiveEnvNames $modelVarNames)
    $customEnvVars = @($wheelEnvVars) + @($modelEnvVars)
    $toolsMeta = [System.Collections.Generic.List[object]]::new()
    $managedUv = Join-ChildPath $voiceHome 'tools\uv.exe'
    $uvReady = [System.IO.File]::Exists($managedUv) -or ($null -ne (Find-ExecutableCommand 'uv.exe'))
    if (-not $uvReady) {
        $toolsMeta.Add([ordered]@{
            id = 'uv'
            version = [string]$catalogObj.uv.version
            provider = 'PyPI'
            size_bytes = [int64]$catalogObj.uv.size
            sha256_pinned = $true
            included_in_estimate = $false
        })
    }
    $toolsMeta.Add([ordered]@{
        id = 'python'
        version = '3.12'
        provider = 'Astral python-build-standalone'
        size_bytes = $null
        sha256_pinned = $false
        included_in_estimate = $false
    })
    $huggingFace = 'Hugging Face'
    $defaultPackageProviders = @('PyPI', 'PyTorch')
    $dependencyFiles = @(
        'windows/common.txt',
        ('windows/' + $backendName + '.txt'),
        'windows/asr.txt'
    )
    $modelItems = @(
        foreach ($componentItem in @($ttsComponent, $asrComponent)) {
            [ordered]@{
                id = [string]$componentItem.id
                repo = [string]$componentItem.repo
                revision = [string]$componentItem.revision
                optional = [bool]$componentItem.optional
            }
        }
    )
    return [ordered]@{
        custom_detected = [bool]($customEnvVars.Count -gt 0)
        review_required = [bool]($customEnvVars.Count -gt 0)
        custom_env_vars = @($customEnvVars)
        tools = @($toolsMeta.ToArray())
        packages = [ordered]@{
            providers = @(if ($wheelEnvVars.Count -eq 0) { $defaultPackageProviders })
            default_providers = @($defaultPackageProviders)
            files = @($dependencyFiles)
            status = if ($wheelEnvVars.Count -gt 0) { 'custom_review_required' } else { 'official_default' }
            review_required = [bool]($wheelEnvVars.Count -gt 0)
        }
        models = [ordered]@{
            providers = @(if ($modelEnvVars.Count -eq 0) { $huggingFace })
            default_provider = $huggingFace
            optional_tts_provider = 'ModelScope'
            asr_provider = $huggingFace
            sha256_pinned = $true
            status = if ($modelEnvVars.Count -gt 0) { 'custom_review_required' } else { 'official_default' }
            review_required = [bool]($modelEnvVars.Count -gt 0)
            items = @($modelItems)
        }
    }
}

function Get-AvailableDiskBytes([string]$voiceHome) {
    $probePath = Format-CanonicalDirectory $voiceHome
    if (-not $probePath) {
        $probePath = [System.IO.Path]::GetFullPath($voiceHome)
    }
    while ($probePath -and (-not (Test-Path -LiteralPath $probePath))) {
        $parentPath = [System.IO.Path]::GetDirectoryName($probePath)
        if ((-not $parentPath) -or ($parentPath -eq $probePath)) {
            break
        }
        $probePath = $parentPath
    }
    if ($probePath -and (Test-Path -LiteralPath $probePath)) {
        $probeItem = Get-Item -LiteralPath $probePath -Force
        $isReparse = [bool]($probeItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
        if ($isReparse -and ($null -ne $probeItem.Target)) {
            $firstTarget = @($probeItem.Target | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) })
            if (($firstTarget.Count -gt 0) -and [System.IO.Path]::IsPathRooted([string]$firstTarget[0])) {
                $probePath = [System.IO.Path]::GetFullPath([string]$firstTarget[0])
            }
        }
    }
    $driveRoot = [System.IO.Path]::GetPathRoot($probePath)
    return [int64][System.IO.DriveInfo]::new($driveRoot).AvailableFreeSpace
}

try {
    # Only the first, directory-selection invocation has VS_OLD but no VOICE_HOME.
    # Return a status code, rather than transferring Unicode paths via cmd stdout.
    if ($env:VS_OLD -and (-not $env:VOICE_HOME)) {
        if (Test-LegacyVoiceHome $env:VS_OLD) {
            exit 11
        }
        exit 10
    }
    $sourceRoot = [System.IO.Path]::GetFullPath($env:VS_ROOT)
    $voiceHome = [System.IO.Path]::GetFullPath($env:VOICE_HOME)
    $modeName = if ($env:VS_MODE) { $env:VS_MODE.ToLowerInvariant() } else { 'welcome' }
    $withAsr = [bool]$env:VS_ASR
    $useJson = [bool]$env:VS_JSON
    $catalog = (Read-Utf8Text (Join-ChildPath $sourceRoot 'studio\catalog.json')) | ConvertFrom-Json
    $manifest = (Read-Utf8Text (Join-ChildPath $sourceRoot 'studio\models.json')) | ConvertFrom-Json
    $settingsPath = Join-ChildPath $voiceHome 'settings.json'
    $settingsObj = if ([System.IO.File]::Exists($settingsPath)) {
        (Read-Utf8Text $settingsPath) | ConvertFrom-Json
    } else {
        $null
    }
    $hfHomeDir = Expand-UserPath $env:HF_HOME
    if (-not $hfHomeDir) {
        $hfHomeDir = Join-ChildPath (Get-UserHomeDirectory) '.cache\huggingface'
    }
    $hfHubDir = Expand-UserPath $env:HF_HUB_CACHE
    if (-not $hfHubDir) {
        $hfHubDir = Join-ChildPath $hfHomeDir 'hub'
    }
    $machine = Get-MachineSummary
    $selectedProfile = $env:VS_PROFILE
    if (-not $selectedProfile) {
        $selectedProfile = [string](Get-ObjectProperty $settingsObj 'profile')
    }
    if (-not $selectedProfile) {
        $selectedProfile = [string]$machine.recommended
    }
    $profileSpec = Get-ObjectProperty $catalog.profiles $selectedProfile
    if ($null -eq $profileSpec) {
        throw [System.InvalidOperationException]::new('Unknown profile.')
    }
    $verifyHashes = ($modeName -ne 'plan')
    $ttsKind = [string]$profileSpec.model
    $commonInventory = @{
        settingsObj = $settingsObj
        catalogObj = $catalog
        manifestObj = $manifest
        voiceHome = $voiceHome
        hfHubDir = $hfHubDir
        verifyHashes = $verifyHashes
        withAsr = $withAsr
    }
    $ttsComponent = Get-ComponentInventory -kind $ttsKind @commonInventory
    $asrComponent = Get-ComponentInventory -kind 'asr' @commonInventory
    $backendName = [string]$profileSpec.backend
    $backendBytes = [int64](Get-ObjectProperty $catalog.package_bytes $backendName)
    $speechPackageBytes = [int64]$catalog.package_bytes.common + $backendBytes
    $fullPackageBytes = $speechPackageBytes + [int64]$catalog.package_bytes.asr
    $ttsDownloadBytes = [int64]$ttsComponent.download_bytes
    $ttsDiskBytes = [int64]$ttsComponent.extra_disk_bytes
    $fullDownloadBytes = $ttsDownloadBytes + [int64]$asrComponent.download_bytes
    $fullDiskBytes = $ttsDiskBytes + [int64]$asrComponent.extra_disk_bytes
    $ttsId = [string]$ttsComponent.id
    $speechOption = New-OptionBudget $false @($ttsId) $ttsDownloadBytes $ttsDiskBytes $speechPackageBytes $catalog
    $fullOption = New-OptionBudget $true @($ttsId, 'asr') $fullDownloadBytes $fullDiskBytes $fullPackageBytes $catalog
    $activeOption = if ($withAsr) { $fullOption } else { $speechOption }
    $sources = Get-SourceSummary $catalog $voiceHome $backendName $ttsComponent $asrComponent
    $diskFreeBytes = Get-AvailableDiskBytes $voiceHome
    $presetSource = if (Test-ObjectProperty $settingsObj 'kimi') { 'external' } else { 'unknown' }
    $profileNames = @($catalog.profiles.PSObject.Properties.Name)
    if ($modeName -eq 'check') {
        $checkReport = [ordered]@{
            machine = $machine
            profile = $selectedProfile
            runtime = $false
            model_files_verified = [bool]$ttsComponent.verified
            synthesis = 'not_tested'
            microphone = 'not_tested'
            speaker = 'not_tested'
        }
        ConvertTo-Json -InputObject $checkReport -Depth 8 -Compress
        exit 0
    }
    $report = [ordered]@{
        machine = $machine
        profile = $selectedProfile
        profiles = @($profileNames)
        cache_verified = [bool]$verifyHashes
        components = @($ttsComponent, $asrComponent)
        disk_free_bytes = [int64]$diskFreeBytes
        preset_source = $presetSource
        runtime = $false
        preview = $true
        bootstrap_required = $true
        options = [ordered]@{
            speech = $speechOption
            speech_and_dictation = $fullOption
        }
        sources = $sources
        model_download_bytes = [int64]$activeOption.model_download_bytes
        model_disk_bytes = [int64]$activeOption.model_disk_bytes
        estimated_download_bytes = [int64]$activeOption.estimated_download_bytes
        recommended_free_bytes = [int64]$activeOption.recommended_free_bytes
        package_bytes = [int64]$activeOption.package_bytes
        runtime_reserve_bytes = [int64]$activeOption.runtime_reserve_bytes
    }
    if ($useJson) {
        ConvertTo-Json -InputObject $report -Depth 8 -Compress
        exit 0
    }
    $template = Read-Utf8Text (Join-ChildPath $sourceRoot 'windows\first-run.txt')
    $gigabytes = @(
        ($activeOption.model_download_bytes / 1e9),
        ($activeOption.package_bytes / 1e9),
        ($activeOption.recommended_free_bytes / 1e9),
        ($diskFreeBytes / 1e9),
        ($activeOption.estimated_download_bytes / 1e9)
    )
    $formatArgs = @(
        $selectedProfile,
        $ttsComponent.label,
        $gigabytes[0],
        $gigabytes[1],
        $gigabytes[2],
        $gigabytes[3],
        $gigabytes[4],
        $voiceHome
    )
    $rendered = $template -f $formatArgs
    Write-Output $rendered
    $customVars = @($sources.custom_env_vars)
    if ($customVars.Count -gt 0) {
        Write-Host ('Custom source env detected (' + ($customVars -join ', ') + '). Verify before installing.')
    }
    if ($machine.experimental) {
        Write-Host 'Experimental Windows 10 22H2 x64: prefer cpu-06. CUDA and full setup unverified.'
    }
    if (-not $machine.supported) {
        Write-Host 'Requires Windows 11 x64 or experimental Windows 10 22H2 x64 (19045).'
        exit 1
    }
    exit 0
} catch {
    ConvertTo-Json -InputObject ([ordered]@{ error = 'Preflight failed. Check Windows permissions, cache and paths.' }) -Compress
    exit 1
}

exit 1
