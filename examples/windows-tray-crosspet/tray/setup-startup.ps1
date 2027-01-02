param([switch]$Uninstall)
$ErrorActionPreference = 'Stop'
$bin = Join-Path $PSScriptRoot 'bin'
$exe = Join-Path $bin 'HachiMicTray.exe'
$icon = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\desktop-pets\CrossPet\CrossPet\AppIcon.ico'))
if (!(Test-Path -LiteralPath $icon -PathType Leaf)) { $icon = $exe }
if (!$Uninstall -and !(Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw "请先运行 build.ps1 构建 $exe"
}
$run = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -ErrorAction SilentlyContinue
if ($null -ne $run.CrossPet) { Write-Warning '检测到 CrossPet 自启项，可能重复启动桌宠。' }
else { Write-Host '未发现 CrossPet Run 自启冲突。' }
$shell = New-Object -ComObject WScript.Shell
$failures = @()
foreach ($folder in 'Desktop','Startup') {
    try {
        $path = Join-Path ([Environment]::GetFolderPath($folder)) '桌宠与朗读.lnk'
        if ($Uninstall) {
            if (Test-Path -LiteralPath $path) {
                Remove-Item -LiteralPath $path
                Write-Host "已删除 $path"
            } else { Write-Host "未找到 $path" }
            continue
        }
        $link = $shell.CreateShortcut($path)
        $link.TargetPath = $exe
        $link.Arguments = '--with-pet'
        $link.WorkingDirectory = $bin
        $link.IconLocation = "$icon,0"
        $link.Save()
        $saved = $shell.CreateShortcut($path)
        if ($saved.TargetPath -ne $exe -or $saved.Arguments -ne '--with-pet' -or $saved.WorkingDirectory -ne $bin) {
            throw "快捷方式验证失败 $path"
        }
        Write-Host "已创建并验证 $path"
    } catch { $failures += $_.Exception.Message }
}
if ($failures.Count) { throw ($failures -join [Environment]::NewLine) }
