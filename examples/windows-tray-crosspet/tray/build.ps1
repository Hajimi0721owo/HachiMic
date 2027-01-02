$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$bin = Join-Path $PSScriptRoot 'bin'
$output = Join-Path $bin 'HachiMicTray.exe'
New-Item -ItemType Directory -Force -Path $bin | Out-Null
$sources = Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' -File | ForEach-Object { $_.FullName }
Write-Host 'Building HachiMicTray (x64, C# 5)...'
$wpf = @('/r:C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF\PresentationFramework.dll', '/r:C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF\PresentationCore.dll', '/r:C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF\WindowsBase.dll', '/r:C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF\WindowsFormsIntegration.dll')
& $compiler /target:winexe /platform:x64 /optimize+ /nologo /langversion:5 /codepage:65001 /warn:4 /warnaserror+ "/out:$output" /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Management.dll /r:System.Web.Extensions.dll /r:System.Xaml.dll $wpf $sources
if ($LASTEXITCODE -ne 0) {
    Write-Host "Compilation failed ($LASTEXITCODE)." -ForegroundColor Red
    exit $LASTEXITCODE
}
Write-Host "Built $output" -ForegroundColor Green



