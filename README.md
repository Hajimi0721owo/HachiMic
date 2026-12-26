<p align="center">
<picture>
  <source media="(prefers-reduced-motion: reduce) and (max-width: 540px)" srcset="docs/cover-mobile.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/cover.png">
  <source media="(max-width: 540px)" srcset="docs/cover-mobile.webp">
  <img src="docs/cover.webp" width="100%" alt="HachiMic 哈基麦 · Give your AI a voice. 给你的 AI 一个声音。">
</picture>
</p>

<h3 align="center">哈基麦 · 你的本地声音工作室</h3>

<p align="center">
  <strong>中文</strong> | <a href="README_EN.md">English</a>
</p>

<p align="center">在网页里复刻音色、逐句配音，也可以让你的 Agent 通过命令行生成语音、开口回答。</p>

<p align="center">
  <a href="#让-agent-帮你安装"><strong>Agent 安装</strong></a> · <a href="#自己安装">手动安装</a> · <a href="#逐句配音">配音</a> · <a href="#ai-对话">对话</a>
</p>

## 让 Agent 帮你安装

把这段话发给能在本机运行命令的 Agent。直接用网页配音无需 AI 账号或 API Key。

```text
请帮我在本机装 Hajimi0721owo/HachiMic。
按 AGENTS.md 先帮我看看这台电脑能不能本地免费跑（读文档不用播报），
查完简短告诉我数据会放在哪、剩余空间、只装配音或连听写一起装各要下载和预留多少、
从哪下载，等我确认要装哪种再动手。
我确认后再装，启动并用随附的哈基米存一句试听 WAV，发我地址和启停方法；
语音留在本机，别用私人音色、别开麦或自动外放。
```

[先看安装影响、下载来源与卸载方法](docs/deployment.md) · [逐项清单](docs/install-plan.json)

<p align="center">
  <img src="docs/for-ai.svg" width="100%" alt="发给本机 Agent，确认方案后自动安装并保存一句试听。打开工作室即可配音，也可接入自己的 AI。">
</p>

## 自己安装

下载完整源码并解压。确认安装前会显示数据目录。新装默认使用 `HachiMic`，识别到旧工作室时沿用 `Voice Studio`。只删除解压的文件夹会保留模型和音色。[查看路径和卸载方法](docs/deployment.md#下次打开停止和卸载)

**升级已有工作室**　等任务结束，退出朗读，用旧版入口停止工作室。将新版解压到新文件夹，从那里启动，沿用原数据目录和端口（包括自定义的 `VOICE_HOME` 和 `VOICE_PORT`）。请保留 `voices/`、`takes/` 和原配置，这样可以继续使用自定义音色和配音历史。试用过朗读的用户还需同步更新前台程序，并核对项目中 Stop 命令的脚本路径。旧版朗读遗留的临时 WAV 不会自动删除。

下表仅列配音模型。语音提问和自动听写另需约 **240 MB** 的模型。[查看含依赖的下载量与建议预留空间](docs/deployment.md#选你需要的功能)。

| 设备 | 配音方案 | 模型大小 |
| :--- | :--- | ---: |
| [Apple 芯片 Mac](docs/usage.md#apple-芯片-mac) | MLX 1.7B | 4.54 GB |
| [Windows 11 x64](docs/windows.md) 预览版 | CPU 或 CUDA 0.6B | 2.52 GB |
| [Windows 10 22H2 x64](docs/windows.md) 实验兼容 · 19045 | CPU 0.6B | 2.52 GB |

<details>
<summary><strong>Mac</strong>　双击「安装声音工作室.command」</summary>

没有 Python 或 uv 也能先看预算。确认后才会把缺少的工具装进工作室专用目录。双击安装会自动打开网页，也可用终端执行以下命令。

```sh
./voice plan
./voice doctor
./voice setup
./voice open
```

- `--with-asr` 加装听写，支持自动填写录音原文和语音提问。预检默认一次给出两档预算，安装时按需加 `--with-asr` 或在交互安装时选第 2 项。
- Mac 使用 Qwen3-TTS 1.7B。工具就绪后，访问 Hugging Face 慢时，可在 `install` 命令后加 `--source modelscope`，从 ModelScope 下载配音模型。听写模型仍从 Hugging Face 下载。

[磁盘预算和缓存设置](docs/deployment.md#用量缓存与恢复)

</details>

<details>
<summary><strong>Windows</strong>　双击 voice.cmd</summary>

没有 Python 也能先检查设备。普通电脑先用 CPU 0.6B，Windows 11 搭配兼容的 NVIDIA 显卡可试 CUDA 0.6B。两者的模型大小相同，运行环境另计。[Windows 快速入门](docs/windows.md)

</details>

<details>
<summary><strong>设备实测</strong>　已验证的机型和限制</summary>

- **Mac**　Apple M5、16 GB 上测过 MLX 1.7B 合成、听写、分句导出和本机 CLI 固定回复。
- **Windows 10**　社区反馈 22H2 x64（19045）可用 CPU 0.6B。CUDA、更早版本和完整安装流程未验证。
- **Windows CPU**　Windows Server 2025 x64 上测过 0.6B 短句合成与导出。普通 Windows 11 办公本的速度待测。
- **Windows NVIDIA**　Windows 11、RTX 3060 Laptop 6 GiB 上测过 0.6B 加速、网页试听、打断与导出。Windows 1.7B 和其他显卡待测。

完整联网冷安装、真实麦克风和扬声器体验仍需按设备验证。暂不支持 Intel Mac 和 Windows ARM。[实测记录与复测步骤](docs/validation.md)

</details>

## 逐句配音

在「文字配音」里输入一句，选中 **预设音色1-哈基米**，点「生成配音」就能下载 WAV。想用自己的声音，可以[录制或导入](docs/import-mobile.png)一段已获授权的 3–20 秒清晰单人录音，核对原文后保存。

<picture>
  <source media="(prefers-reduced-motion: reduce) and (max-width: 520px)" srcset="docs/review-mobile.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/review.png">
  <source media="(max-width: 520px)" srcset="docs/mobile.gif">
  <img src="docs/studio.gif" width="100%" alt="把第一句改成「列车一转弯，海就到了」，单句重配后回听，第二句保持不变">
</picture>

<p align="center"><sub>只重配第一句，第二句保持原样。演示已静音并缩短等待时间。</sub></p>

1. **选读法**　导入[两句示例](docs/example.json)，为每句生成两个版本，点 A、B 对比试听。
2. **改一句**　给海浪声留两秒，把开场改成「列车一转弯，海就到了」，只重配这一句。
3. **导出**　台词可以读「二零二七」，字幕写「2027」。点「音频与字幕」导出整段 WAV、分句音频、SRT 和脚本。

<p align="center">
  <img src="docs/timeline.svg" width="100%" alt="逐句配音流程：A/B 对比挑读法，单句重配并插入两秒留白，读音与字幕分离导出">
</p>

[完整界面](docs/review.png) · [使用手册](docs/usage.md) · [演示复测](docs/validation.md#首页演示复测)

<details>
<summary>从命令行生成候选，再到网页选段</summary>

先打开 `start` 返回的 `first_url`。下例只用随附的哈基米（`preset_source=bundled`），试听文件已存在时请换文件名。发现旧绑定时先核对授权，勿自动换声。Windows 见[首次试听](docs/windows.md#给本机-agent)。

```sh
./voice start --json
./voice list --json
./voice verify --voice kimi --bundled --out ~/Hi.wav --json
```

点击返回的 `file` 所指的 WAV 试听。满意后再生成分句候选。

```sh
./voice batch docs/example.json --voice kimi --takes 2 --out narration.zip --json
```

打开返回的 `review` 地址试听。改选后请从网页重新导出。结束所有任务后，用 `./voice stop` 或 `.\voice.cmd stop` 释放模型。[更多命令与数据管理](docs/usage.md#命令行配音)

</details>

## AI 对话

点「接入我的 AI」，把指令发给能在本机执行命令并等待回复的 Agent。看到「AI 正在听」后发一句话。按 <kbd>Esc</kbd> 停播，接着追问。

<picture>
  <source media="(max-width: 520px)" srcset="docs/conversation-mobile.png">
  <img src="docs/conversation.png" width="100%" alt="两轮本机演示，先写列车旁白，再请 AI 缩短句子，给海浪声留两秒">
</picture>

<p align="center"><sub>图中由哈基米朗读本机 CLI 的固定回复。<a href="docs/agents.md#让当前会话开口">查看接入步骤</a></sub></p>

配音和听写在本机完成。对话由你接入的 Agent 回答，你确认发送的文字可能交给云端模型。能否连续对话，取决于当前会话的工具权限和等待能力。

<p align="center">
  <img src="docs/privacy.svg" width="100%" alt="本地隐私边界：参考录音、声纹与本地模型推理不离机，仅用户确认发送的纯文字可接入 AI Agent">
</p>

Safari 会等整段合成后再播放。若浏览器拦截自动播放，点消息旁的扬声器即可。Mac Safari 26.3 用预先合成的 WAV 验证了取消、打断和重播。手机端尚未验收。

只想听 Codex 的回复？[实验性朗读示例](docs/codex-voice.md)**默认关闭**。手动授权一个项目中的一个会话，最长 15 分钟，只读以「朗读：」开头的最终短答。模型常驻和流式播放可分别开启。过滤可能漏掉隐私，请只用于非敏感会话。

在 Apple 芯片 Mac 上使用 MLX 1.7B 测试时，首句和第二句都在整句合成完成前向内存接收器送出了音频。Windows 11 使用随附音色时可能等整句生成完再播。原生 Stop 自动触发和新版朗读的实际听感尚未验证。

## 社区贡献

感谢以下朋友分享问题、方案和实测经验。我们据此在 HachiMic 中独立实现了相关功能，未合并这三份 PR。

- [@tiramisu-sama](https://github.com/tiramisu-sama) · [#1](https://github.com/Hajimi0721owo/HachiMic/pull/1) 反馈 Safari 对话无声，提出兼容播放方案。
- [@Laolai66](https://github.com/Laolai66) · [#4](https://github.com/Hajimi0721owo/HachiMic/pull/4) 建议支持 Windows 10，分享 22H2 x64 上 CPU 0.6B 的实测结果。
- [@vvv017](https://github.com/vvv017) · [#5](https://github.com/Hajimi0721owo/HachiMic/pull/5) 为 Windows 上的 Codex、Dot 和 Antigravity 提出自动朗读方案。

如想补充署名或实测范围，欢迎自愿提交只改 README 的文档 PR。这里的致谢与 GitHub 自动生成的 Contributors 名单相互独立。

## 社区实践 · 在 Windows 上听任务结果

[vvv017](https://github.com/vvv017) 在[文档 PR #7](https://github.com/Hajimi0721owo/HachiMic/pull/7) 中分享了[社区方案 #5](https://github.com/Hajimi0721owo/HachiMic/pull/5) 的用法。给 Codex、Dot 和 Antigravity 各选一种音色，让它们**先用一句话说结果，再把命令、文件路径和报错日志放进代码块**。听到「有一项测试没通过，先别发布」时，光凭声音就知道该切回哪个窗口看详情。

这套方案中的 Codex 示例从 `Stop` 事件取出最终回复，跳过代码块，把剩余文字交给本机的 HachiMic 朗读。播放器会逐段检查音频。如果某段没通过检查，就重新生成一次，仍不合格就跳过该段。

**社区脚本未随 HachiMic 发布。** v0.4.0 随附的[实验性朗读示例](docs/codex-voice.md)仅支持 Codex。它只读以「朗读：」开头的单行最终短答，遇到代码或多行文本会跳过整条回复。

## 许可与声音权利

**[Apache-2.0](LICENSE)** 适用于 HachiMic 的自有代码。四段哈基米参考音和逐字稿的使用范围见[录音与配文许可](presets/LICENSE.md)。

欢迎用哈基米的声音做视频、播客等作品并获得收益。也希望你能在作品简介里提一句 HachiMic 和原作者的 B 站账号，帮我们小小地宣传一下。

**出售音色包、收费解锁该音色、提供付费合成或代配服务，须先取得我们的书面同意。** 已按旧版许可获得的授权不受影响。

只使用本人或明确获准的录音，按适用规定标识 AI 合成内容，不冒充、不误导。

---

<p align="center">
  <strong>想在自己的项目里使用同款加速？</strong>
  <br>
  <a href="https://github.com/Hajimi0721owo/qwen3-tts-turbo"><strong>Qwen3-TTS Turbo</strong></a>
  <br>
  <sub>HachiMic 在兼容的 Windows 设备上<br>已内置该加速方案，无需另装。</sub>
</p>

<p align="center">
  <a href="docs/agents.md">Agent</a> · <a href="docs/usage.md#数据与权限">隐私</a> · <a href="docs/sources.md">来源</a> · <a href="docs/adr.md">架构</a> · <a href="CHANGELOG.md">更新</a>
</p>
