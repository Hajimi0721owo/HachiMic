# Read-only VOICE_HOME guard shared by preflight.cmd and bootstrap.cmd.
# Rejects file targets and any path resolving to or inside VS_ROOT via directories, junctions, or symlinks.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$script:validationMessage = $null

function Join-ChildPath([string]$basePath, [string]$childPath) {
    return [System.IO.Path]::Combine($basePath, $childPath)
}

function Trim-TrailingSeparators([string]$fullPath) {
    $normalized = [System.IO.Path]::GetFullPath($fullPath)
    $rootPath = [System.IO.Path]::GetPathRoot($normalized)
    if ($rootPath -and $normalized.Equals($rootPath, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $rootPath
    }
    $trimmed = $normalized.TrimEnd('\', '/')
    if ($rootPath -and ($trimmed + [System.IO.Path]::DirectorySeparatorChar).Equals($rootPath, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $rootPath
    }
    return $trimmed
}

function Format-DirectoryPrefix([string]$fullPath) {
    $normalized = [System.IO.Path]::GetFullPath($fullPath)
    $trimmed = $normalized.TrimEnd('\', '/')
    return ($trimmed + [System.IO.Path]::DirectorySeparatorChar)
}

function Test-PathWithinRoot([string]$candidatePath, [string]$rootPath) {
    $candidatePrefix = Format-DirectoryPrefix $candidatePath
    $rootPrefix = Format-DirectoryPrefix $rootPath
    return $candidatePrefix.StartsWith($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase)
}

function Resolve-ReparseTarget([string]$linkPath, [string]$rawTarget) {
    $cleanTarget = $rawTarget.Trim()
    if ($cleanTarget.StartsWith('\\?\UNC\', [System.StringComparison]::OrdinalIgnoreCase)) {
        $cleanTarget = '\\' + $cleanTarget.Substring(8)
    } elseif ($cleanTarget.StartsWith('\\?\', [System.StringComparison]::Ordinal) -or
              $cleanTarget.StartsWith('\??\', [System.StringComparison]::Ordinal)) {
        $cleanTarget = $cleanTarget.Substring(4)
    }
    if (-not [System.IO.Path]::IsPathRooted($cleanTarget)) {
        $parentDir = [System.IO.Path]::GetDirectoryName($linkPath)
        $cleanTarget = Join-ChildPath $parentDir $cleanTarget
    } elseif ($cleanTarget.StartsWith('\') -and (-not $cleanTarget.StartsWith('\\'))) {
        $driveRoot = [System.IO.Path]::GetPathRoot($linkPath)
        $cleanTarget = Join-ChildPath $driveRoot $cleanTarget.TrimStart('\')
    }
    return (Trim-TrailingSeparators $cleanTarget)
}

function Resolve-TargetPath([string]$rawPath, [bool]$rejectLeafFile) {
    if ([string]::IsNullOrWhiteSpace($rawPath)) {
        throw [System.ArgumentException]::new('Empty path.')
    }
    $currentPath = Trim-TrailingSeparators $rawPath
    $pendingTail = @()
    $maxHops = 32
    for ($hop = 0; $hop -lt $maxHops; $hop++) {
        $missingSegments = @()
        while ($currentPath -and (-not (Test-Path -LiteralPath $currentPath))) {
            $leafName = [System.IO.Path]::GetFileName($currentPath)
            if ($leafName) {
                $missingSegments = @($leafName) + $missingSegments
            }
            $parentPath = [System.IO.Path]::GetDirectoryName($currentPath)
            if ((-not $parentPath) -or ($parentPath -eq $currentPath)) {
                break
            }
            $currentPath = $parentPath
        }
        $pendingTail = @($missingSegments) + @($pendingTail)
        if (-not $currentPath -or (-not (Test-Path -LiteralPath $currentPath))) {
            foreach ($tailSegment in $pendingTail) {
                $currentPath = Join-ChildPath $currentPath $tailSegment
            }
            return (Trim-TrailingSeparators $currentPath)
        }
        $ancestorChain = @()
        $cursor = $currentPath
        while ($cursor) {
            $ancestorChain = @($cursor) + @($ancestorChain)
            $nextParent = [System.IO.Path]::GetDirectoryName($cursor)
            if ((-not $nextParent) -or ($nextParent -eq $cursor)) {
                break
            }
            $cursor = $nextParent
        }
        $redirected = $false
        for ($index = 0; $index -lt $ancestorChain.Count; $index++) {
            $segmentPath = $ancestorChain[$index]
            $item = Get-Item -LiteralPath $segmentPath -Force
            $isReparse = [bool]($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
            $targets = @(
                if ($isReparse -and ($null -ne $item.Target)) {
                    @($item.Target) | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) }
                }
            )
            if ($targets.Count -gt 0) {
                $rebased = Resolve-ReparseTarget $segmentPath ([string]$targets[0])
                for ($childIndex = $index + 1; $childIndex -lt $ancestorChain.Count; $childIndex++) {
                    $childName = [System.IO.Path]::GetFileName($ancestorChain[$childIndex])
                    if ($childName) {
                        $rebased = Join-ChildPath $rebased $childName
                    }
                }
                foreach ($tailSegment in $pendingTail) {
                    $rebased = Join-ChildPath $rebased $tailSegment
                }
                $currentPath = Trim-TrailingSeparators $rebased
                $pendingTail = @()
                $redirected = $true
                break
            }
        }
        if ($redirected) {
            continue
        }
        if ($rejectLeafFile -and (Test-Path -LiteralPath $currentPath -PathType Leaf)) {
            $script:validationMessage = 'VOICE_HOME cannot point to a file.'
            throw [System.IO.IOException]::new('file')
        }
        $canonicalPath = (Get-Item -LiteralPath $ancestorChain[0] -Force).FullName
        for ($index = 1; $index -lt $ancestorChain.Count; $index++) {
            $segmentItem = Get-Item -LiteralPath $ancestorChain[$index] -Force
            $canonicalPath = Join-ChildPath $canonicalPath $segmentItem.Name
        }
        foreach ($tailSegment in $pendingTail) {
            $canonicalPath = Join-ChildPath $canonicalPath $tailSegment
        }
        return (Trim-TrailingSeparators $canonicalPath)
    }
    throw [System.IO.IOException]::new('Too many symbolic link or junction hops.')
}

function Assert-ExternalHome([string]$rawRoot, [string]$rawHome) {
    if ([string]::IsNullOrWhiteSpace($rawRoot) -or [string]::IsNullOrWhiteSpace($rawHome)) {
        $script:validationMessage = 'Preflight failed. Check VOICE_HOME and permissions.'
        throw [System.ArgumentException]::new('paths')
    }
    $resolvedRoot = Resolve-TargetPath $rawRoot $false
    $lexicalRoot = [System.IO.Path]::GetFullPath($rawRoot)
    $resolvedHome = Resolve-TargetPath $rawHome $true
    $lexicalHome = [System.IO.Path]::GetFullPath($rawHome)
    foreach ($rootCandidate in @($resolvedRoot, $lexicalRoot)) {
        foreach ($homeCandidate in @($resolvedHome, $lexicalHome)) {
            if (Test-PathWithinRoot $homeCandidate $rootCandidate) {
                $script:validationMessage = 'Set VOICE_HOME outside the HachiMic source directory.'
                throw [System.InvalidOperationException]::new('directory')
            }
        }
    }
}

try {
    Assert-ExternalHome $env:VS_ROOT $env:VOICE_HOME
    exit 0
} catch {
    if ($env:VS_HOME_CONTEXT -eq 'bootstrap') {
        $failure = $_.Exception.GetBaseException()
        $payload = [ordered]@{
            error = 'Windows setup failed'
            stage = 'paths'
            kind = $failure.GetType().Name
            hresult = $failure.HResult
            line = $_.InvocationInfo.ScriptLineNumber
            column = $_.InvocationInfo.OffsetInLine
        }
        ConvertTo-Json -InputObject $payload -Compress
        exit 1
    }
    $message = if ($script:validationMessage) {
        $script:validationMessage
    } else {
        'Preflight failed. Check VOICE_HOME and permissions.'
    }
    ConvertTo-Json -InputObject ([ordered]@{ error = $message }) -Compress
    exit 1
}

exit 1
