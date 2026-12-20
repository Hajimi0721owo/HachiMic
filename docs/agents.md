# HachiMic（哈基麦）· 本地 Agent 接入指南

## 先确认能在用户的电脑执行命令

在 HachiMic 项目根目录运行命令。已有的 voice-studio 目录可继续使用，无需移动用户数据。不要把服务器或远程沙箱的环境误认成用户的电脑。工作室默认监听本地回环端口。本机终端可用、麦克风可用、当前会话能连续调用工具，是三个独立条件。

**Windows 11 x64 预览**　先按 [Windows 指南](windows.md) 安装。用 `.\voice.cmd` 替换下文的 `./voice`。先运行 `.\voice.cmd plan --json`，再以选定的 `--profile cpu-06`、`cuda-06` 或 `cuda-17` 做 `doctor` 和 `install`。确认后才可加 `--yes`，按需加 `--with-asr`。以 `first_url` 引导用户。所有 Windows 合成命令都要明确给出授权音色 ID。传动态文稿或回答用 `--text-file` 或进程的 UTF-8 标准输入，勿拼接到 shell。Windows 默认按段返回音频。兼容的 `cuda-06` 自动加速，首次合成后核对 `status --json` 的 `cuda_graph` 与 `main_graph`。网页[流式试听](windows.md#加速与流式试听)由用户主动开启。`cuda_preview` 表示可尝试，实际交付以任务的 `delivery` 为准。停播和取消计算是两件事。`check --json` 仅做只读检查，`check --install-runtime` 会安装依赖，须另获同意。

**Mac 安装步骤**

1. 运行 `./voice plan --json`，再运行 `./voice doctor --json` 复核权重。若文件存在而未通过校验，使用后者估算。当前需要 Apple Silicon。若环境无法读取硬件信息，明确表示未知。
2. 给用户解释 `components` 的用途与 `download_bytes`、`extra_disk_bytes`。只配音选择 tts，语音听写和语音提问另加 asr。本机合成无需按次调用云服务，Python 运行环境、缓存、重试网络流量另算。外部已核对的资源只读复用，绝不要删除或移动原件。
3. 用户已有自定义目录时，使用 `./voice bind tts "目录"`、`./voice bind asr "目录"`。不要把私人路径、用户参考音或授权材料写进公开文档。
4. 选定后运行 `./voice install --yes --json`，需要听写才加 `--with-asr`。安装前核对[模型条款](sources.md)。如更新已运行服务，等用户无活跃任务后再停止并重新启动。运行 `./voice start --json` 取得 URL，优先交付 `first_url`。
5. 运行 `./voice list --json`。全新安装可直接用「预设音色1-哈基米」试音。确认名称和 ID 后，按用户意愿运行 `./voice verify --voice kimi --json`。可用 `./voice say --voice kimi --seed 13 --json` 生成欢迎语，不自动外放。若存在旧绑定，先与用户核对，不擅自调用私人声音。要创建新音色，给出工作室地址加 `/voices?new`，等待用户授权、试听、保存并指定音色 ID。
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
