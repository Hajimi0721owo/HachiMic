# HachiMic（哈基麦）使用手册

[返回首页](../README.md) · [自己安装](#自己安装) · [命令行配音](#命令行配音) · [数据与权限](#数据与权限) · [开发者](#开发者)

## 选哪种方案

| 电脑 | 建议从这里开始 | 已经测过的范围 |
| --- | --- | --- |
| Apple 芯片 Mac | MLX 1.7B，模型约 4.54 GB | M5 16 GB 上做过合成、听写、分句导出与本机 CLI 对话测试 |
| Windows 10 22H2 x64（19045） | 实验兼容，优先 CPU 0.6B | 社区反馈可用，CUDA 与完整流程未验证 |
| Windows 11 x64 普通电脑 | CPU 0.6B，模型约 2.52 GB，先试短句 | 在 Windows Server 2025 x64 跑通过合成与导出，普通 Windows 11 办公本速度待测 |
| Windows 11 x64 搭配 NVIDIA | 建议先试 CUDA 0.6B | RTX 3060 Laptop 6 GiB 上测过合成加速、网页试听、打断和导出。Windows 1.7B 和其他显卡待测 |

Windows 为预览版。可选听写模型另约 240 MB。表中未计 Python 和依赖。完整联网冷安装、真实麦克风和扬声器体验仍需按设备验证。详见[实测条件与复测步骤](validation.md)。

## 用网页配第一句

1. [安装](#自己安装)后，Mac 双击「打开声音工作室.command」或执行 `./voice open`，Windows 双击 `voice.cmd` 或执行 `.\voice.cmd open`。默认地址为[本地工作台](http://127.0.0.1:8794/)，更改端口后以启动输出为准。
2. 配音模型就绪后，直接用「预设音色1-哈基米」试一句。它的[参考录音和配文](../presets/LICENSE.md)已随附，不需要麦克风。原来选过自建音色的浏览器会记住选择。另有[三种可选语气](../examples/references/README.md)，按需手动导入。
3. 在「文字配音」写一句话，点「生成配音」，满意后下载 WAV。点标题里的紫色名字可切换音色。也可以从图卡试听或带入文稿。查看[窄屏界面](mobile.png)。
4. 想用自己的声音，去「音色库」新建音色。确认授权后录制或[导入音频](import-mobile.png)，选 3–20 秒清晰单人录音。核对或手填原文，给音色取名，点「合成试听」。听完再点「保存并使用」。
5. 关闭浏览器后服务可能继续运行。确认没有其他任务后，Mac 用 `./voice stop`，Windows 用 `.\voice.cmd stop` 释放模型。没有设置开机自启。

## 连续聊天

在「AI 对话」点「接入我的 AI」，把指令复制给信任的本机 Agent。看到「AI 正在听」后选一个话题，可以先改写再发送。第一条消息发送成功后，进入连续聊天。提问在右，回答在左。用底部输入框继续聊天，回车发送，Shift + 回车换行。录音提问需要听写模型。每次先转写给你看，再由你确认发送。

- 点击「打断回答」或按 Esc 停播。点击回复旁的扬声器，用当前音色重听。
- 往上翻时，收到回答也能留在原处。点「有新回复」回到最新一轮。
- 换音色和查看接入指令会保留未发送的文字。临时聊天只在当前页面内保留，刷新、结束或关闭后清除。若 AI 停止等待，需让它重新执行接入指令。
- 工作室负责本地听写与发声。回答内容与上下文由你选择的 AI 提供。确认发送的文字可能交给云端模型，沿用该服务的数据与计费规则。网页列出的 Agent 仅供尝试，是否支持连续等待要在当前会话验证。

## 自己安装

先取得完整源码，进入项目根目录执行命令。需要协助时可将[安装说明](../README.md#让-agent-帮你安装)发给能在这台电脑上执行命令的 Agent。

### Windows 11 x64 预览与 Windows 10 22H2 x64 实验版

双击 `voice.cmd`，先看设备和下载量，再按提示准备 Python、选择普通电脑或 NVIDIA 方案。只配音可以手填录音原文，跳过听写。可直接使用随附预设。完整说明、无模型检查和实测方法见 [Windows 快速入门](windows.md)。

下列命令只检查，不安装。没有 Python 也可运行。

```powershell
.\voice.cmd plan --json
.\voice.cmd doctor --json
.\voice.cmd check --json
```

Windows 采用 PyTorch。Windows 10 建议优先选 CPU 0.6B，CUDA 尚未验证。兼容的 `cuda-06` 设备默认使用 CUDA Graph。已保存的音色可在网页打开[流式试听](windows.md#加速与流式试听)，默认关闭。正式导出始终完整合成。先试短稿，实际速度由本机决定。当前 Windows 验证范围见[验收说明](validation.md)。

### Apple 芯片 Mac

Apple 芯片 Mac 可先用系统工具检查，无需先安装 Python 或 uv。引导入口会说明[缺少的工具与用量](deployment.md#mac-缺少工具时)，确认后在工作室目录准备 Python 3.12 和 uv。可选 [FFmpeg](https://ffmpeg.org/) 用于不变调变速，未安装仍可按原速配音。网页不需要 Node、容器或 CDN。

双击「安装声音工作室.command」按提示选择。终端用户可先检查再运行 `./voice setup`。

```sh
./voice plan
./voice doctor
```

有可用的 Python 时，`plan` 快速检查文件是否齐全，`doctor` 逐个校验 SHA-256；单次执行即同时计算仅配音与加装听写两档预算和来源摘要，不会重复读取模型。没有 Python 时两者都按无缓存估算。会查找标准 Hugging Face（`HF_HOME` / `HF_HUB_CACHE`）、ModelScope（`MODELSCOPE_CACHE` 及默认目录）缓存以及用户曾指定的目录。自定义模型目录可在安装前绑定，源文件保持只读。

```sh
./voice bind tts "/path/to/Qwen3-TTS-12Hz-1.7B-Base"
./voice bind asr "/path/to/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
```

工具齐备后，也可以跳过交互引导，选择一条安装命令。安装默认从 Hugging Face 下载模型，已通过校验的模型不会重复下载。如需从 ModelScope 获取 Qwen，添加 `--source modelscope`，听写仍来自 Hugging Face。

```sh
./voice install              # 合成与复刻
./voice install --with-asr   # 另加听写与自动读音核对
```

| 组件与用途 | 模型大小 |
| --- | ---: |
| Qwen3-TTS 12Hz 1.7B Base<br>配音与复刻必需 | 约 4.54 GB |
| SenseVoiceSmall INT8<br>录音听写、对话语音输入、候选质检 | 约 240 MB |

运行 `./voice doctor --json`，一次查看两档方案（`options.speech` 与 `options.speech_and_dictation`）校验本地缓存后的预计下载字节数和建议预留空间。

表中为无缓存时的模型文件大小，不含 Python、应用依赖、临时文件、重试流量和合成结果。全新安装建议按 `doctor --json` 的 `recommended_free_bytes` 预留，含所缺工具、模型和依赖的合计估算见 `estimated_download_bytes`。详见[安装与恢复](deployment.md)。安装脚本按文件续传，服务端不支持续传时会重新下载该文件。安装或更改绑定后，停止已启动的服务，再打开。

运行 `./voice open`，按[网页步骤](#用网页配第一句)试听哈基米或创建音色。

## 命令行配音

安装配音模型后即可使用 CLI，无需先打开网页。运行 `./voice list --json` 核对音色。下面以随附的 `kimi` 为例，Windows PowerShell 把 `./voice` 换成 `.\voice.cmd`，另见 [Windows 命令示例](windows.md)。要换成自己的声音，把 `kimi` 换成该音色的 ID。

Mac 省略 `--voice` 时只会使用可用的 `kimi`。已有旧绑定时先看[兼容说明](adr.md#旧版外部音色)。Windows 必须明确指定 `--voice`。

```sh
./voice verify --voice kimi --json
./voice say "海风吹过站台。" --voice kimi --out first.wav --json
```

`say` 不覆盖已有文件。`verify` 会实际合成通用欢迎语、读取 WAV 并在可用时听写。验证本身不打开麦克风或扬声器。Mac 新安装可加 `--bundled --out ~/HachiMic.wav` 只用随附预设并保存这次试听，已有文件不会被覆盖。保存时请分别查看 `synthesis` 和 `asr_check`。

## 给一段视频配音

1. 直接贴入文稿后点「分句」，或导入[示例文稿](example.json)和 TXT 文件。最多 80 句，每句最长 300 字。粘贴超长内容后可点「转为分句」，原稿不会直接截到 300 字。
2. 在「分句」里区分朗读稿与字幕。朗读「二零二七」，画面保留「2027」。
3. 在「候选」或调节图标中设置每句生成 1–3 条。A/B/C 按钮同时选用和试听，提醒只做参考，最终听感由你判断。
4. 改一句后点「重配」，只替换该句。改变语速和音色只影响之后的生成。点「整段试听」，再点「音频与字幕」导出 ZIP。也能单独下载 SRT 字幕。查看[分句界面](review.png)。
5. ZIP 中有整段 WAV、分句 WAV、按选定音频精确时长和句间停顿生成的逐句 SRT、包含原句编号和种子的 script.json。底部播放器只下载当前正在预览的内容。

也可以让 Agent 生成一批，再在网页选段。示例使用哈基米，请选择尚未使用的输出文件名。

```sh
./voice batch docs/example.json --voice kimi --takes 2 --out narration.zip --json
```

打开返回的 `review` 地址即可试听各句的候选。CLI 导出的 ZIP 是初选稿，网页改选后重新导出。网页会在当前标签页的会话存储中保留编辑状态，重要项目关闭前请导出。配音历史保存在本地，批次可从「历史记录 → 整组」重新打开。

## 数据与权限

- 仅监听 `127.0.0.1`。为单个可信系统账户使用，不开放局域网或公网。跨站浏览器请求受限，同机原生应用仍可能访问本地端口或当前账户的文件。不要共享系统账户或端口。
- 新装默认目录为 Mac 的 `~/Library/Application Support/HachiMic` 或 Windows 的 `%LOCALAPPDATA%\HachiMic`。识别到旧工作室时沿用 `Voice Studio`，无需迁移配置、音色或历史记录。推理环境、模型、配置、自建音色与历史都放在源码目录外。可用 `VOICE_HOME` 指定外部目录、`VOICE_PORT` 选择端口。一个数据目录只运行一个实例。
- 录音需授权。未保存的参考音仅临时保留，取消或过期清除。保存后参考录音、录音文字与授权时间写入当前用户目录，文件未额外加密。可在音色库删除自建音色，已保存的历史成品需另行删除。原始导入文件、导出和备份不联动。
- 普通配音保留文稿与结果，不会云端同步。网页对话的临时音频和消息不进入配音历史。Agent 收到的文本受该 Agent 的记录策略约束。只使用有权使用的声音，让听众知道内容由 AI 合成。
- 可停止服务后备份 `voices/` 和 `takes/` 到受保护的位置。卸载时先停止，再按需要移除应用专用目录。不要删除绑定的外部模型、录音或其他项目。
- 损坏的下载可在重新执行 `./voice doctor` 后按原方案安装。使用同一目录的现有工作室需重启。打开失败先看 `./voice status` 和应用目录内 `studio.log`，分享诊断前移除本地路径等私人内容。

## 开发者

提交前检查暂存文件和截图。请勿提交 `*.voice`、`takes/`、`settings.json`、`control`、本地接入指令、私有路径或导出文件。

[catalog.json](../studio/catalog.json) 指定模型仓库、固定快照和 Windows 推理方案。[models.json](../studio/models.json) 按模型列出所需文件的相对路径、字节数和 SHA-256 校验值。仓库不含模型权重。

阅读 [架构和取舍](adr.md)、[界面说明](ui-notes.md)、[CLI 与 Agent 协作](agents.md)、[验收说明](validation.md)、[变更记录](../CHANGELOG.md)。暂不支持 Intel Mac、Windows ARM 和全双工通话。[Apache-2.0](../LICENSE) 仅适用于项目有权授权的自有代码。音色和第三方素材见[来源与许可](sources.md)。
