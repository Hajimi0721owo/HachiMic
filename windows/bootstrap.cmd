@echo off
rem Called only after consent. Keep the machine's normal PowerShell and TLS policies.
if not defined VS_ROOT exit /b 1
set "VS_UV="
for %%U in (uv.exe) do set "VS_UV=%%~$PATH:U"
if exist "%VOICE_HOME%\tools\uv.exe" set "VS_UV=%VOICE_HOME%\tools\uv.exe"
"%VS_PS%" -NoLogo -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; $step='paths';" ^
  "function Get-Sha256($fileName) {" ^
  "  $sha=[System.Security.Cryptography.SHA256]::Create();" ^
  "  try {" ^
  "    $stream=[System.IO.File]::OpenRead($fileName);" ^
  "    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','') }" ^
  "    finally { $stream.Dispose() };" ^
  "  } finally { $sha.Dispose() };" ^
  "};" ^
  "try {" ^
  "  $root=[IO.Path]::GetFullPath($env:VS_ROOT);" ^
  "  $target=[IO.Path]::GetFullPath($env:VOICE_HOME);" ^
  "  $prefix=$target.TrimEnd([IO.Path]::DirectorySeparatorChar)+[IO.Path]::DirectorySeparatorChar;" ^
  "  if ($prefix.StartsWith($root,[StringComparison]::OrdinalIgnoreCase)) { throw 'directory' };" ^
  "  $step='architecture';" ^
  "  $arch=if($env:PROCESSOR_ARCHITEW6432){$env:PROCESSOR_ARCHITEW6432}else{$env:PROCESSOR_ARCHITECTURE};" ^
  "  if($arch -ne 'AMD64'){ throw 'architecture' };" ^
  "  $step='windows-build';" ^
  "  if(!$env:VS_SMOKE -and [Environment]::OSVersion.Version.Build -lt 22000){throw 'platform'};" ^
  "  $step='create-tools'; $tools=[IO.Path]::Combine($target,'tools');" ^
  "  [void][IO.Directory]::CreateDirectory($tools);" ^
  "  $step='write-test'; $test=[IO.Path]::Combine($tools,[IO.Path]::GetRandomFileName());" ^
  "  [IO.File]::WriteAllText($test,'ok'); [IO.File]::Delete($test);" ^
  "  if ($env:VS_UV) { exit 0 };" ^
  "  $step='read-catalog'; $catalog=[IO.File]::ReadAllText([IO.Path]::Combine($root,'studio\catalog.json')) | ConvertFrom-Json;" ^
  "  $spec=$catalog.uv; $dest=[IO.Path]::Combine($tools,'uv.exe');" ^
  "  $zipPath=[IO.Path]::Combine($tools,'uv.whl.part');" ^
  "  $step='download-uv'; $curl=[IO.Path]::Combine($env:SystemRoot,'System32\curl.exe');" ^
  "  if ([IO.File]::Exists($curl)) {" ^
  "    & $curl -q --proto '=https' --fail --silent --location --retry 2 --max-time 180 --output $zipPath $spec.url;" ^
  "    if ($LASTEXITCODE -ne 0) {$step='download-uv-curl-'+$LASTEXITCODE; throw 'network'};" ^
  "  } else { Invoke-WebRequest -UseBasicParsing -Uri $spec.url -OutFile $zipPath };" ^
  "  $step='verify-size'; if ([IO.FileInfo]::new($zipPath).Length -ne $spec.size) { throw 'size' };" ^
  "  $step='verify-sha256'; if ((Get-Sha256 $zipPath) -ne $spec.sha256) { throw 'checksum' };" ^
  "  $step='load-zip'; Add-Type -AssemblyName System.IO.Compression;" ^
  "  $step='load-zip-filesystem'; Add-Type -AssemblyName System.IO.Compression.FileSystem;" ^
  "  $step='open-wheel'; $archive=[IO.Compression.ZipFile]::OpenRead($zipPath);" ^
  "  try {" ^
  "    $step='find-uv'; $entry=$archive.GetEntry('uv-'+$spec.version+'.data/scripts/uv.exe');" ^
  "    if (!$entry) { throw 'entry' };" ^
  "    $step='extract-uv'; $part=$dest+'.part';" ^
  "    [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,$part,$true);" ^
  "    $step='activate-uv'; [IO.File]::Move($part,$dest);" ^
  "  } finally { $archive.Dispose() };" ^
  "  $step='remove-wheel'; [IO.File]::Delete($zipPath);" ^
  "} catch {" ^
  "  $failure=$_.Exception.GetBaseException();" ^
  "  [ordered]@{error='Windows setup failed';stage=$step;kind=$failure.GetType().Name;hresult=$failure.HResult;" ^
  "    line=$_.InvocationInfo.ScriptLineNumber;column=$_.InvocationInfo.OffsetInLine} | ConvertTo-Json -Compress; exit 1" ^
  "}"
if errorlevel 1 exit /b 1
if not defined VS_UV set "VS_UV=%VOICE_HOME%\tools\uv.exe"
set "UV_PYTHON_INSTALL_DIR=%VOICE_HOME%\tools\python"
"%VS_UV%" --no-config --cache-dir "%VOICE_HOME%\cache\uv" venv --quiet --no-project --python 3.12 "%VOICE_HOME%\tools\cli" 1>&2
if not errorlevel 1 exit /b 0
echo {"error":"Could not prepare Python 3.12.","stage":"create-cli","kind":"UvExit","code":%errorlevel%}
exit /b 1
