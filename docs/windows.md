# HachiMic 哈基麦 · 在 Windows 上配好第一句

Windows 11 x64 本地预览。先试一小句。配音不需要订阅、API Key 或云端算力。速度和可用内存要以你的电脑实测为准。Windows 默认按段合成，兼容的显卡可开启流式试听。0.6B CPU 已在 Windows Server 2025 验证短句，普通 Windows 11 办公本待测。0.6B CUDA 已在 Windows 11 的 RTX 3060 Laptop 实测，1.7B CUDA 待测。测试范围见[验收记录](validation.md)。

**Windows 10 实验兼容**　只放行 22H2 x64（用 winver 核对内部版本 19045）。社区反馈 CPU 0.6B 可以配音，尚未验证完整冷安装、听写和 CUDA。预检返回 `machine.experimental=true`，首次即使检测到 NVIDIA 也建议选 1。保留既有或明确指定的方案。更早版本和 ARM64 不在范围内。

## 双击安装

1. 把完整项目解压到本机的普通目录，如 `D:\HachiMic`，双击根目录的 **`voice.cmd`**。保留 `windows`、`presets`、`examples` 和 `studio` 等子目录。请先确认来源可信，遵循公司的软件安装策略。
2. 未安装时会先检查系统、磁盘与现有模型。按 **Y** 只准备 uv 和隔离的 Python 3.12，按 **N** 退出。随后选择下表中的方案。想自己填写录音原文就跳过听写。看完更新后的下载量和空间提示，确认后才下载所选组件。安装器会先测试依赖和设备计算，失败时不会下载新权重。
3. 工作室会打开「文字配音」。新安装默认选中「预设音色1-哈基米」。写一句话，按 **Ctrl + 回车**，再点「下载 WAV」。使用随附预设无需麦克风。
4. 如需自建音色，在音色库确认授权，录制或导入 3–20 秒单人 WAV。核对原文，给音色取名，点「合成试听」。听完后点「保存并使用」。若浏览器限制自动播放，点「点此播放」即可。

下次直接双击 `voice.cmd`。浏览器关闭后服务可能仍在运行。结束其他任务后，在项目目录的 PowerShell 执行 `.\voice.cmd stop` 释放模型。请仅使用[本人或已明确授权的声音](sources.md)。

| 选项 | 使用场景 | 模型文件 | Python 依赖包 |
| --- | --- | ---: | ---: |
| 1 · `cpu-06` | 普通办公本、核显、未使用 CUDA 的电脑。CPU 全精度，先试短句 | 0.6B · 2.516 GB | 约 331 MB |
| 2 · `cuda-17` | NVIDIA 显卡，先验证驱动和可用显存 | 1.7B · 4.544 GB | 约 3.09 GB |
| 3 · `cuda-06` | NVIDIA 显存紧张，或想在相同模型下对比 CPU | 0.6B · 2.516 GB | 约 3.09 GB |
| 加装 `--with-asr` | SenseVoice 听写、录音提问和读音核对 | 约 240 MB | 约 20 MB |

表中为无缓存时的文件大小，GB 按十进制计算。依赖包按 Windows x64 锁定文件估算，另有 uv（缺少时约 27 MB）、Python、构建依赖、解压、失败重试与成品。预留空间是预算，不能代表实际峰值或显存。可选 FFmpeg 只在变速时需要。Windows 11 自动推荐只参考第一张 NVIDIA 卡，约 8 GB 显存作为尝试 1.7B 的分界，并非最低配置。系统不会代装驱动、自动换档或把语音上传。

## 给本机 Agent

在项目根目录运行。下面以 CPU 为例，替换 `--profile` 后可比较不同方案。运行一条 `doctor --json` 即可逐文件核对 SHA-256，并在 `options` 与 `sources` 中一次返回仅配音、配音加听写两档预算及脱敏来源摘要（仅快速看大小可用 `plan --json`）。`VOICE_HOME` 必须设在源码目录外。已有授权缓存可设置当前终端的 `VOICE_TTS_DIR`、`VOICE_ASR_DIR`、`HF_HOME`、`HF_HUB_CACHE` 或 `MODELSCOPE_CACHE`。预检也会识别默认 Hugging Face 和 ModelScope 缓存。

```powershell
.\voice.cmd doctor --profile cpu-06 --json
```

先从 `options.speech` 与 `options.speech_and_dictation` 说明两档的 `estimated_download_bytes` 合计下载估算和 `recommended_free_bytes` 建议预留空间，核对 `disk_free_bytes` 与 `sources`。需要明细时再展开所选档位和 `components` 中各项用途。`model_download_bytes` 是所选模型预计新增下载量，`model_disk_bytes` 包含本地复制，`package_bytes` 是待安装依赖包预算，`runtime_reserve_bytes` 是运行环境预留量。完整缓存只读绑定，部分缓存按文件复用，换档可共享约 682 MB 分词器权重。未装 Python 时由系统 PowerShell 预检，运行环境按新装估算。

用户确认后，执行与所选功能一致的方案。如需听写，在安装时加 `--with-asr`。检测到自定义包源环境变量时会拦截提示核对。若已启动，先确认没有进行中的任务，再停止。需要换源时，`--source modelscope` 仅更换 Qwen 下载源，校验标准相同。

```powershell
.\voice.cmd install --profile cpu-06 --yes --json
.\voice.cmd start --json
```

若预检发现外部绑定，启动前先核对授权。把返回的 `first_url` 给用户。自动试音需要 `preset_source=bundled`，并用 `list` 核实 `kimi` 对应「预设音色1-哈基米」。来源不明时先停下，不能仅凭音色名判断。

```powershell
.\voice.cmd list --json
.\voice.cmd verify --voice kimi --bundled --out "$HOME\HachiMic.wav" --json
```

交付 `file` 指向的试听，分别说明 `synthesis` 和 `asr_check` 的结果。以后可用下面的命令合成自己准备的 UTF-8 短稿。自建音色由用户在网页授权、试听并保存，再把 `kimi` 换成指定 ID。

```powershell
.\voice.cmd say --text-file .\line.txt --voice kimi --out .\first.wav --json
```

`say` 不覆盖已有文件。Agent 传递任意文字优先用 `--text-file`，或用 `--text-file -` 并通过进程标准输入写入 UTF-8 字节。避免将用户文稿或回答拼进批处理命令。接入已有 AI 另见 [Agent 指南](agents.md)，以网页复制的本机命令为准。

## 只检查，不下载模型

- **默认只读**　`.\voice.cmd check --json` 输出脱敏设备和文件状态，不启动服务、不安装依赖、不合成。
- **检查真实运行库与服务**　以下操作需同意下载所选运行环境。在空白临时目录运行，默认 CPU，无须任何录音。用普通账户执行，机器只需能访问官方软件源。即使有本地模型也不会载入。

```powershell
.\voice.cmd check --install-runtime --profile cpu-06 --yes --json
```

可加 `--with-asr` 检查听写库导入。只有具备 NVIDIA 驱动和 GPU 的机器才适合选择 CUDA。检查包括实际矩阵运算、导入 Qwen、启动回环服务、读取网页和脚本、验证缺模型提示并关停。首次引导会尝试清理本次创建的 `VS-Probe-*` 目录，失败时提示保留在系统临时目录。`synthesis: not_tested` 表示没有验证合成。成功退出不代表麦克风、扬声器或音色质量通过。

- **完整体验检查**　安装后本人在 Edge 上完成录制、试听和导出，试一次拒绝麦克风后导入文件。经授权可运行 `.\voice.cmd check --voice 音色ID --json`，用同一音色临时合成四次欢迎语，首条单列，后面三条取中位数。`already_loaded` 表示第一条前模型是否已加载，`elapsed_ms` 包含取回和校验 WAV，`playable_ms` 是服务端首个可用音频块的时间，`rtf` 为推理耗时除以音频时长。人工确认实际出声、音色和读音。测试后可在音色库删除自建音色、在历史记录另删成品。

如需反馈，仅分享 `check --json` 返回的结果与现象。不要分享原始日志、配对码、录音、音色文件或包含路径的终端截图。

## 加速与流式试听

`cuda-06` 默认在兼容时使用 CUDA Graph，无需加装组件或转换模型。首次合成需要建图和校验，之后可复用。这里只支持锁定的 PyTorch 2.10.0+cu128、qwen-tts 0.1.1、Transformers 4.57.3、单张原生 BF16 显卡和 SDPA。主模型图支持 SM 8.6、SM 12.0 的 0.6B 和 1.7B；SM 12.0 与 1.7B 的主模型图使用融合 RMSNorm 和 cuDNN 注意力，首帧校验不通过时会自动回退，合成结果不保证与关闭图时逐字节一致。流式试听目前只在 SM 8.6 的 0.6B 上验收过。CPU 与 Mac 延续各自原有路径。

- **确认加速**　在第一次合成后打开「运行环境」或执行 `.\voice.cmd status --json`。`cuda_graph` 对应声码预测，`main_graph` 对应主模型。`active` 表示已校验并使用，`pending` 等待首轮校验，`unsupported` 表示条件不符，`fallback` 表示已回退，`off` 表示未开启。尚未加载时先看 `loaded`。两项可分别回退。
- **试听文稿**　在文字配音、音色库或 AI 对话页打开「流式试听」。开关默认关闭，在当前标签页共用。选已保存音色和原速，点「试听文稿」可以提前听到片段。再点一次或按 Esc 停止。首次试听可能需要额外时间建解码图。短参考音或设备不支持时会提示按段播放。
- **保存成品**　流式片段会随上下文略有差异。临时试听和对话不写历史。请用「生成配音」制作成品，再从播放器下载 WAV。变速、新建音色核对、分句候选和正式导出使用完整波形。

排查时先确认没有其他任务，在当前 PowerShell 停止本工作室并设置开关后重启。以下示例关闭全部 CUDA Graph，仍在 GPU 上运行原始 SDK。

```powershell
.\voice.cmd stop
$env:VOICE_CUDA_GRAPH = '0'
.\voice.cmd start --json
```

仅关主模型图可改用 `VOICE_MAIN_GRAPH=0`，仅关闭流式试听入口可用 `VOICE_CUDA_PREVIEW=0`。关闭主模型图也会关闭流式试听。恢复默认时先停服务，移除本次设置的进程变量（如 `Remove-Item Env:VOICE_CUDA_GRAPH`）后再启动。无需更改系统变量。

## NVIDIA 真机短句验收

在获授权的 Windows x64 测试机上打开 Windows PowerShell 5.1。没有可用显卡或只通过了设备检查时，请保留「未实测 CUDA 合成」的结论。

1. 运行 `nvidia-smi`，按上文的 `plan`、`doctor` 核对驱动、可用显存和下载量。要复测下方加速方案请选择 `--profile cuda-06`。另测 1.7B 时请重新预检并确认。确认后按同一方案执行 `install` 和 `start --json`。安装过程已包含 CUDA 张量运算，测试这台机器无需先装 CPU 版。
2. 在这台机器上用[系统语音合成器](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer.setoutputtowavefile?view=netframework-4.8.1)生成临时参考音。只用获准用于本地测试的合成声音，无需复制个人录音或预设。

```powershell
Add-Type -AssemblyName System.Speech
$reader = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $line = 'On a bright morning I opened the window and listened to the birds in the garden.'
    if ($reader.Voice.Culture.TwoLetterISOLanguageName -eq 'zh') {
        $line = '今天阳光很好，我打开窗户，听见花园里的小鸟在唱歌。'
    }
    $sample = Join-Path $env:TEMP ("voice-test-" + [guid]::NewGuid() + ".wav")
    $reader.SetOutputToWaveFile($sample)
    $reader.Speak($line)
} finally {
    $reader.Dispose()
}
$sample
$line
```

3. 打开 `first_url`，在「音色库」点「导入」，确认授权后选择 3–20 秒的样音，填写输出的原文，试听并保存为「测试旁白」。用不同的新稿「列车穿过山谷，远处就是大海。」生成并下载 WAV。在另一窗口运行 `nvidia-smi -l 1`，记录合成期间的显存和 GPU 利用率变化。核对 `.\voice.cmd status --json` 的 `profile` 为所选 CUDA 方案，实际播放文件，核对读音和 24 kHz 单声道 PCM16 格式。
4. 复测加速时用同一已授权音色、文稿和 `--seed 13` 执行 `.\voice.cmd say "列车穿过山谷，远处就是大海。" --voice 音色ID --seed 13 --out fast.wav`。关闭图并重启后换新文件名复测。SM 8.6 的 0.6B 可继续用 `Get-FileHash` 核对逐字节一致；SM 12.0 或 1.7B 使用融合算子，改为核对成品时长、离线听写和听感，不要求哈希相同。每种配置先预热，再测三次取中位数。
5. 恢复默认，确认新页面的流式开关为关，打开后分别试文稿、停播、切音色和正式生成。对话可用本机固定回答核对打断。确认试听不进历史，正式 WAV 可下载。`status` 的 `cuda_preview` 仅表示可尝试，实际任务的 `delivery` 以 `stream` 或 `segment` 标记结果。
6. 仅记录测试机型、驱动、方案、耗时、音频时长和听评结果。需要稳定计时时可另跑上面的四次欢迎语检查。测试后移除临时音色、配音历史和测试文件。不要附带原始路径、样音或成品。

## 出现问题时

- 设备或驱动检测失败可手选 CPU。CUDA 不可用时检查 NVIDIA 驱动。遇到 DLL 错误先检查 [Microsoft Visual C++ x64 运行库](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist)。遇到系统策略限制，请让管理员核实，勿关闭安全防护。
- 下载中断后用相同方案重试。只有通过校验的完整文件才会启用。长路径、文件锁或权限错误可换到较短的本地路径，避免同步目录。新装默认使用 `%LOCALAPPDATA%\HachiMic`，识别到旧工作室时沿用 `%LOCALAPPDATA%\Voice Studio`。请保留 `voices` 和 `takes`。可在首次启动前用 `VOICE_HOME` 选择源码目录以外的个人目录。
- 网页打不开时先运行 `.\voice.cmd status --json`。若宿主回收了后台进程，在自己的终端执行 `.\voice.cmd serve`，保留窗口。端口冲突可在同一终端设置 `VOICE_PORT` 后启动。请勿在多个端口同时使用同一数据目录。

## 依赖依据

[锁定清单](../windows/common.txt) 面向 CPython 3.12、win_amd64。安装时 uv 校验每个文件的摘要。CPU 和 CUDA 使用 [PyTorch 官方索引](https://pytorch.org/get-started/previous-versions/#v2100) 的同版 torch 与 torchaudio，分别锁定 [CPU](../windows/cpu.txt) 和 [cu128](../windows/cu128.txt)。[可选的听写库](../windows/asr.txt) 另装。使用 [uv 0.11.26](https://pypi.org/project/uv/0.11.26/#files) 的 Windows x64 包做兜底，仅校验后提取 uv.exe。模型来源及固定版本见[来源说明](sources.md)和[组件目录](../studio/catalog.json)。

首次引导使用 Windows PowerShell 5.1 的 [Add-Type](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/add-type?view=powershell-5.1) 加载 [系统的 .NET Framework](https://learn.microsoft.com/en-us/dotnet/framework/get-started/system-requirements) 压缩程序集。先按[文件流校验 SHA-256](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.hashalgorithm.computehash?view=netframework-4.8.1)，再用 [ZipFile.OpenRead](https://learn.microsoft.com/en-us/dotnet/api/system.io.compression.zipfile.openread?view=netframework-4.8.1) 和 [ExtractToFile](https://learn.microsoft.com/en-us/dotnet/api/system.io.compression.zipfileextensions.extracttofile?view=netframework-4.8.1) 仅提取指定条目。遇到错误时，可根据 `stage` 和 `kind` 定位失败步骤。
