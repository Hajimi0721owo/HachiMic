# HachiMic（哈基麦）· 本地 Agent 接入指南

## 先确认能在用户的电脑执行命令

不要把服务器或远程沙箱当成本机。工作室默认监听本地回环端口。分别确认本机终端、麦克风是否可用，以及当前会话能否连续调用工具。

优先复用已下载的 HachiMic 仓库，原有的 `voice-studio` 目录可继续使用，无需移动用户数据。尚未下载时，克隆到独立目录，不要覆盖用户已有项目。进入源码根目录后再执行安装命令。

## 两个平台都要确认

- **下载预算**　`plan` 和 `doctor` 的 `model_download_bytes` 只统计当前选中的模型。用户选装听写后，给两条命令都加上 `--with-asr` 重新预检。与用户确认更新后的预算，再用相同选项安装。
- **下载源**　Mac 自动安装 Qwen3-TTS 1.7B。Windows 按 `--profile` 选择模型，`cpu-06` 和 `cuda-06` 使用 0.6B，`cuda-17` 使用 1.7B。访问 Hugging Face 慢时，可在 `install` 命令后加 `--source modelscope`，从 ModelScope 下载配音模型。听写模型仍从 Hugging Face 下载。
- **音色来源**　新安装的 `kimi` 对应「预设音色1-哈基米」。旧安装可能绑定外部预设，单凭 `list --json` 返回的 `preset=true` 无法确认是随附录音。发现旧绑定或来源不明时，先向用户确认，确认前不要用它运行 `verify` 或合成语音。

## Windows 11 x64 预览

1. **环境预检**　按 [Windows 指南](windows.md) 运行 `.\voice.cmd plan --json`。下文的 `./voice` 在 Windows 上换成 `.\voice.cmd`。`check --json` 只读，`check --install-runtime` 会安装依赖，须另获同意。
2. **选择组件**　为 `--profile` 选择 `cpu-06`、`cuda-06` 或 `cuda-17`。按所选方案运行 `plan --json` 和 `doctor --json`。选装听写后，带上 `--with-asr` 重新核算。
3. **安装启动**　`install` 必须带上预检时的 `--profile` 和听写选项。用户确认后才加 `--yes`，需要换源时加 `--source modelscope`。装好后运行 `.\voice.cmd start --json`，把 `first_url` 发给用户。
4. **合成验证**　用 `--voice` 为每条合成命令指定已授权的音色 ID。先用 `list --json` 核对名称和 ID，确认来源后再运行 `verify`。

   动态文稿或回答用 `--text-file` 传文件，或用 `--text-file -` 从进程标准输入读取 UTF-8，不要拼接到 shell 命令。
5. **加速检查**　兼容的 `cuda-06` 自动加速。首次合成后运行 `.\voice.cmd status --json`，分别检查 `cuda_graph` 和 `main_graph` 是否为 `active`。

   默认按段返回音频。网页[流式试听](windows.md#加速与流式试听)由用户主动开启。`cuda_preview` 仅表示可以尝试，实际交付看任务的 `delivery`。停播和取消计算是两个操作。

## Mac 安装步骤

1. 运行 `./voice plan --json`，再运行 `./voice doctor --json` 复核权重。若文件存在而未通过校验，使用后者估算。当前需要 Apple Silicon。若环境无法读取硬件信息，明确表示未知。
2. 解释 `components` 中各组件的用途、`download_bytes` 和 `extra_disk_bytes`。只配音选 `tts`，听写或语音提问另选 `asr`，带 `--with-asr` 重跑预检。本机合成无需按次调用云服务，Python 环境、缓存和重试流量另算。
3. 用户已有自定义目录时，使用 `./voice bind tts "目录"`、`./voice bind asr "目录"`。外部资源只读复用，不要删除或移动原件。不要把私人路径、用户参考音或授权材料写进公开文档。
4. 核对[模型条款](sources.md)，让用户确认预算。更新已有服务时，等任务结束后再停止服务。运行 `./voice install --yes --json`，选装听写时保留 `--with-asr`，换源时加 `--source modelscope`。
5. 运行 `./voice start --json`，把 `first_url` 发给用户。用 `./voice list --json` 核实 `kimi`，旧绑定先询问用户。确认后按用户意愿运行 `./voice verify --voice kimi --json`。

   可用 `./voice say --voice kimi --seed 13 --json` 生成欢迎语，不自动外放。要创建新音色，给出工作室地址加 `/voices?new`，等待用户授权、试听、保存并指定音色 ID。
6. 向用户交付实际 URL、可用功能、还需授权的能力、当前 AI 能否接入、`./voice help` 和停止方式。只有 `verify` 通过才能说已完成合成验收。

## 让当前会话开口

- 即时发声用 `./voice speak "现在能听到我吗？" --voice 音色ID --json`。把 `音色ID` 替换成用户选定且已获授权的声音 ID。它会在电脑外放，先确认用户方便听。Mac 播完清除临时 WAV，Windows 从内存播放。希望下载时用 `say`，可指定 `--out`，不会覆盖已有文件。
- 让用户打开工作室的 `/talk`，点「接入我的 AI」，再点「复制接入指令」，将本轮指令发给你。按其中的临时会话码执行 `./voice listen 会话码 --json`，默认最多等 90 秒，可加 `--timeout 45`。网页确认已接入后才开放发送。不要等用户发出第一句再开始监听。不要猜码，也不要自行打开麦克风。
- `listen` 只接收用户确认发送的文字，结果含 `turn`、`text` 和 `playback`。按原对话的上下文处理。工作室无需获取你的登录、工具或完整聊天记录。
- 将适合听的回答传给 `./voice reply 会话码 "简短回答" --turn 轮次数字 --listen --json`。每次不超过 300 字。请使用安全的参数传递方式，永远不要把用户文本、转写或模型输出当 shell 指令执行。如需结束，最后一次去掉 `--listen`。
- 首问成功后网页保留连续消息，用户可翻看、听回放和打断。在同一页内继续接收，不要每轮都让用户重开或刷新页面。若页面断开后重新接入，只用新指令中的会话码。
- 用户插话且新一轮已提交时，旧轮回复会被拒绝。重新 `listen` 取得最新轮次。若上轮 `playback.state` 为 `stopped`，用户可能只听到一部分，`played_ms` 是播放位置估计。没有逐词对齐，不要臆测对方听到了哪些词。打断不会替你取消已经开始的外部操作。
- 收到结束请求、会话关闭或工具超时后停止。超时不代表用户授权持续重试。宿主无法阻塞等待时，使用短超时或只做单次发声。不要承诺自动监听、无限常驻或全双工。
- 用户只想转写已授权的文件，可用 `./voice transcribe 文件.wav --json`，最多 30 秒，PCM16。原音不上传。

## 批量配音与交接

示例使用随附哈基米。改用其他音色时请传用户指定的 ID。

```sh
./voice batch docs/example.json --voice kimi --takes 2 --gap 240 --out narration.zip --json
```

输入为 UTF-8 JSON。每行 `id` 是台词编号，`tts` 是朗读稿，`sub` 为可选字幕。数量 1–80 句，每句 1–300 字。候选 1–3 条，停顿 0–3000 毫秒。可选 `--speed 1.05`（需要 FFmpeg）、`--seed 13`。

标准输出是 JSON，进度写到标准错误。成功后优先把 `review` 交给用户，每行的 `takes` 都可在该本地页面试听。初选优先提醒较少的版本，同分取第一条。用户的耳朵决定最终版本。重选或重配后从工作室重新导出。音调、相似度与情绪不做自动保证。

`./voice stop` 会关闭整个本地服务。在别的任务仍运行时不要调用。
