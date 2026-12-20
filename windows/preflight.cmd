@echo off
rem Read-only fallback when the Python entry point does not yet exist.
rem Each quoted segment is a literal PowerShell command fragment. No user input is evaluated.
if not defined VS_ROOT exit /b 1
"%VS_PS%" -NoLogo -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);" ^
  "function Get-Sha256($fileName) {" ^
  "  $sha=[System.Security.Cryptography.SHA256]::Create();" ^
  "  try {" ^
  "    $stream=[System.IO.File]::OpenRead($fileName);" ^
  "    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','') }" ^
  "    finally { $stream.Dispose() };" ^
  "  } finally { $sha.Dispose() };" ^
  "};" ^
  "function Read-Data($name) { [IO.File]::ReadAllText((Join-Path $env:VS_ROOT $name)) | ConvertFrom-Json };" ^
  "function Folder-List($kind) {" ^
  "  if ($settings.$kind) { $settings.$kind };" ^
  "  if ($kind -eq 'asr') { $env:VOICE_ASR_DIR } else { $env:VOICE_TTS_DIR };" ^
  "  Join-Path $env:VOICE_HOME ('models\'+$kind);" ^
  "  $repo=$catalog.models.$kind.repo;" ^
  "  $snapshots=Join-Path $hub ('models--'+$repo.Replace('/','--')+'\snapshots');" ^
  "  if (Test-Path -LiteralPath $snapshots) { Get-ChildItem -LiteralPath $snapshots -Directory | ForEach-Object { $_.FullName } };" ^
  "  Join-Path $env:USERPROFILE ('.cache\modelscope\hub\models\'+$repo);" ^
  "};" ^
  "function Inventory($kind) {" ^
  "  $model=$catalog.models.$kind; $files=$manifest.$kind; $matched=@{}; $whole=$null;" ^
  "  $managed=Join-Path $env:VOICE_HOME ('models\'+$kind);" ^
  "  $dirs=@(Folder-List $kind);" ^
  "  if ($kind -eq 'tts') { $dirs+=@(Folder-List 'tts06') };" ^
  "  if ($kind -eq 'tts06') { $dirs+=@(Folder-List 'tts') };" ^
  "  $names=@($files.PSObject.Properties.Name);" ^
  "  foreach ($dir in ($dirs | Where-Object { $_ } | Select-Object -Unique)) {" ^
  "    $hits=0;" ^
  "    foreach ($name in $names) {" ^
  "      $path=Join-Path $dir $name; $spec=$files.$name;" ^
  "      if (![IO.File]::Exists($path)) { continue };" ^
  "      if ([IO.FileInfo]::new($path).Length -ne $spec.size) { continue };" ^
  "      if ($verify -and (Get-Sha256 $path) -ne $spec.sha256) { continue };" ^
  "      $hits++; if (!$matched[$name] -or $dir -eq $managed) { $matched[$name]=$dir };" ^
  "    };" ^
  "    if ($hits -eq $names.Count) { $whole=$dir; break };" ^
  "  };" ^
  "  $total=0L; $copy=0L; $need=0L;" ^
  "  foreach ($name in $names) {" ^
  "    $size=$files.$name.size; $total+=$size;" ^
  "    if ($whole -or $matched[$name] -eq $managed) { continue };" ^
  "    if ($matched[$name]) { $copy+=$size; continue };" ^
  "    $part=[IO.FileInfo]::new((Join-Path $managed ($name+'.part')));" ^
  "    $need+=$size; if ($part.Exists -and $part.Length -lt $size) { $need-=$part.Length };" ^
  "  };" ^
  "  $source=if (!$whole){'missing'}elseif($whole -eq $managed){'managed'}else{'external'};" ^
  "  [ordered]@{id=$kind;label=$model.label;repo=$model.repo;revision=$model.revision;source=$source;" ^
  "    ready=[bool]$whole;verified=($verify -and [bool]$whole);optional=($kind -eq 'asr');" ^
  "    selected=($kind -ne 'asr' -or [bool]$env:VS_ASR);total_bytes=$total;download_bytes=$need;" ^
  "    copy_bytes=$copy;extra_disk_bytes=($need+$copy)};" ^
  "};" ^
  "try {" ^
  "  $catalog=Read-Data 'studio\catalog.json'; $manifest=Read-Data 'studio\models.json';" ^
  "  $settings=@{}; $file=Join-Path $env:VOICE_HOME 'settings.json';" ^
  "  if([IO.File]::Exists($file)) { $settings=[IO.File]::ReadAllText($file) | ConvertFrom-Json };" ^
  "  $hub=$env:HF_HUB_CACHE; if(!$hub){$hf=$env:HF_HOME; if(!$hf){$hf=Join-Path $env:USERPROFILE '.cache\huggingface'}; $hub=Join-Path $hf 'hub'};" ^
  "  $arch=if($env:PROCESSOR_ARCHITEW6432){$env:PROCESSOR_ARCHITEW6432}else{$env:PROCESSOR_ARCHITECTURE};" ^
  "  $build=[Environment]::OSVersion.Version.Build; $supported=($arch -eq 'AMD64' -and $build -ge 22000);" ^
  "  $machine=[ordered]@{platform='Windows';arch=$arch;build=$build;supported=$supported;recommended='cpu-06';gpu=$null};" ^
  "  try { $machine.memory_bytes=(Get-CimInstance Win32_ComputerSystem -OperationTimeoutSec 5).TotalPhysicalMemory } catch {};" ^
  "  $smi=Get-Command nvidia-smi.exe -CommandType Application -ErrorAction SilentlyContinue;" ^
  "  if ($smi) {" ^
  "    $gpu=(& $smi.Source '--query-gpu=driver_version,memory.total,memory.free' '--format=csv,noheader,nounits' '--id=0' 2>$null);" ^
  "    if ($gpu -match '^([0-9.]+),\s*(\d+),\s*(\d+)') {" ^
  "      $machine.gpu=@{driver=$Matches[1];total_mib=[int]$Matches[2];free_mib=[int]$Matches[3]};" ^
  "      $machine.recommended=if([int]$Matches[2] -ge 7500){'cuda-17'}else{'cuda-06'};" ^
  "    };" ^
  "  };" ^
  "  $profile=$env:VS_PROFILE; if (!$profile){ $profile=$settings.profile }; if (!$profile){ $profile=$machine.recommended };" ^
  "  $choice=$catalog.profiles.$profile; if(!$choice){throw 'profile'};" ^
  "  $verify=($env:VS_MODE -ne 'plan'); $tts=Inventory $choice.model; $asr=Inventory 'asr';" ^
  "  $net=$tts.download_bytes; $disk=$tts.extra_disk_bytes; $sizes=$catalog.package_bytes; $backend=$choice.backend;" ^
  "  $packages=$sizes.common+$sizes.$backend;" ^
  "  if($env:VS_ASR){$net+=$asr.download_bytes; $disk+=$asr.extra_disk_bytes; $packages+=$sizes.asr};" ^
  "  $free=[IO.DriveInfo]::new([IO.Path]::GetPathRoot($env:VOICE_HOME)).AvailableFreeSpace;" ^
  "  $reserve=3L*$packages+800000000L;" ^
  "  $result=[ordered]@{machine=$machine;profile=$profile;profiles=@($catalog.profiles.PSObject.Properties.Name);" ^
  "    components=@($tts,$asr);model_download_bytes=$net;model_disk_bytes=$disk;disk_free_bytes=$free;" ^
  "    package_bytes=$packages;runtime_reserve_bytes=$reserve;runtime=$false;preview=$true;bootstrap_required=$true};" ^
  "  if($env:VS_MODE -eq 'check') {" ^
  "    $result=[ordered]@{machine=$machine;profile=$profile;runtime=$false;model_files_verified=$tts.verified;" ^
  "      synthesis='not_tested';microphone='not_tested';speaker='not_tested'};" ^
  "  };" ^
  "  if($env:VS_JSON -or $env:VS_MODE -eq 'check'){ $result | ConvertTo-Json -Depth 6 -Compress } else {" ^
  "    $template=[IO.File]::ReadAllText((Join-Path $env:VS_ROOT 'windows\first-run.txt'));" ^
  "    $template -f $profile,$tts.label,($net/1e9),($packages/1e9),(($reserve+$disk)/1e9),($free/1e9);" ^
  "    if (!$supported){ Write-Host 'Windows 11 x64 required.'; exit 1 };" ^
  "  };" ^
  "} catch { @{error='Preflight failed. Check Windows permissions, cache and paths.'} | ConvertTo-Json -Compress; exit 1 }"
exit /b %errorlevel%
