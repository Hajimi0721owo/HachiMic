<p>
<picture>
  <source media="(prefers-reduced-motion: reduce) and (max-width: 540px)" srcset="docs/cover-mobile.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/cover.png">
  <source media="(max-width: 540px)" srcset="docs/cover-mobile.webp">
  <img src="docs/cover.webp" width="100%" alt="HachiMic 哈基麦 · Give your AI a voice. 给你的 AI 一个声音。">
</picture>
</p>

**HachiMic（哈基麦）** 是本地声音工作室。用随附的哈基米或已获授权的声音配旁白、导出字幕，也能让 AI 读出刚改好的稿子。

[**Agent 安装**](#让-agent-帮你安装)  [Mac](#mac)  [Windows](#windows)  [手册](docs/usage.md)  [试听](examples/references/README.md)

## 一句旁白，两种读法

导入[示例文稿](docs/example.json)，给每句生成两个版本。点 A、B 对比读法。想给海浪声留两秒？改短开场，只重配第一句。

<picture>
  <source media="(prefers-reduced-motion: reduce) and (max-width: 520px)" srcset="docs/review-mobile.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/review.png">
  <source media="(max-width: 520px)" srcset="docs/mobile.gif">
  <img src="docs/studio.gif" width="100%" alt="把第一句改成「列车一转弯，海就到了」，单句重配后回听，第二句保持不变">
</picture>

第二句保持原样。读「二零二七」，字幕可以写「2027」。点「音频与字幕」导出整段 WAV、分句音频、SRT 和脚本。

[查看完整界面](docs/review.png) · [演示说明](docs/validation.md#首页演示复测)（静音，已缩短等待时间）

## 让 Agent 帮你安装

把项目链接或目录和这段话发给能在你电脑上运行命令的 Agent。

> 请在本机安装 HachiMic。先读 AGENTS.md 和 docs/agents.md，运行 plan 和 doctor，告诉我设备支持情况、能复用的模型和下载量。等我选好组件再安装。把启动结果里的 first_url 发给我。用 list 确认「预设音色1-哈基米」后，运行 verify --voice kimi --json。没有这个预设就先问我，不要自行选用私人音色。不要上传录音或自动外放。最后告诉我如何打开、停止，以及当前对话能否接入。

## 自己安装

先下载完整源码。网页配音无需 AI 账号或 API Key。模型按需下载，也可以只读复用已有缓存。录音、配音和可选听写都在本机完成。

### Mac

Apple 芯片 Mac 需要 Python 3.9+ 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。双击 **安装声音工作室.command**，或在项目目录依次执行以下命令。

```sh
./voice plan
./voice doctor
./voice install
./voice open
```

配音模型约 4.54 GB。要自动填写录音原文或用语音提问，把安装命令换成 `./voice install --with-asr`，听写模型另约 240 MB。[磁盘预算和缓存设置](docs/usage.md#apple-芯片-mac)

### Windows

Windows 11 x64 预览版。解压后双击 **voice.cmd**，没有 Python 也能先检查。普通电脑先选 CPU，兼容的 NVIDIA 显卡建议先试 CUDA 0.6B。两种 0.6B 方案的模型均约 2.52 GB，运行环境另计。[Windows 快速入门](docs/windows.md)

想在自己的 Python 项目里用这套 Windows 加速？我们把它做成了独立库 [Qwen3-TTS Turbo](https://github.com/Hajimi0721owo/qwen3-tts-turbo)。使用 HachiMic 无需另装。

<details>
<summary>我的电脑测过吗？</summary>

- **Mac**　Apple M5、16 GB 上测过 MLX 1.7B 合成、听写、分句导出和本机 CLI 固定回复。
- **Windows CPU**　Windows Server 2025 x64 上测过 0.6B 短句合成与导出。普通 Windows 11 办公本的速度待测。
- **Windows NVIDIA**　Windows 11、RTX 3060 Laptop 6 GiB 上测过 0.6B 加速、网页试听、打断与导出。Windows 1.7B 和其他显卡待测。

完整联网冷安装、真实麦克风和扬声器体验仍需按设备验证。暂不支持 Intel Mac 和 Windows ARM。[实测记录与复测步骤](docs/validation.md)

</details>

## 让第一句话开口

装好配音模型，打开[文字配音](docs/studio.png)。新安装已选中 **预设音色1-哈基米**，无需录音。写下第一句，点「生成配音」，满意后下载 WAV。

想换种语气？试听[平稳讲解、晚安收尾和反转吐槽](examples/references/README.md)，选喜欢的那段导入。每段都附有逐字稿。

想换成自己的声音？点紫色音色名，选「新建音色」。确认授权后录制或[导入 3–20 秒清晰单人录音](docs/import-mobile.png)，核对原文，合成试听后保存。

<details>
<summary>从命令行生成候选，再到网页选段</summary>

下面用随附的哈基米（`kimi`）。要换音色，用第一条命令找到你已获授权的音色 ID，替换 `kimi`。Windows PowerShell 将 `./voice` 换成 `.\voice.cmd`。

```sh
./voice list --json
./voice verify --voice kimi --json
./voice batch docs/example.json --voice kimi --takes 2 --out narration.zip --json
```

打开返回的 `review` 地址试听。改选后请从网页重新导出。结束所有任务后，用 `./voice stop` 或 `.\voice.cmd stop` 释放模型。[更多命令与数据管理](docs/usage.md#命令行配音)

</details>

## 听 AI 把改稿读出来

在「AI 对话」点「接入我的 AI」，把接入指令发给能在本机执行命令并等待回复的 Agent。看到「AI 正在听」后发一句话。按 Esc 停播，接着追问。

<picture>
  <source media="(max-width: 520px)" srcset="docs/conversation-mobile.png">
  <img src="docs/conversation.png" width="100%" alt="两轮本机演示，先写列车旁白，再请 AI 缩短句子，给海浪声留两秒">
</picture>

图中用随附的哈基米朗读本机 CLI 的固定回复。实际回答来自你接入的 Agent。确认发送的文字可能交给云端模型，连续对话取决于当前会话的工具权限和等待能力。[接入步骤](docs/agents.md#让当前会话开口)

## 许可与声音权利

自有代码采用 [Apache-2.0](LICENSE)。四段哈基米参考音和逐字稿按[录音与配文许可](presets/LICENSE.md)提供，可免费复刻、改编、分享、再分发和商用，无需署名。其他声音请仅使用本人或已获授权的录音，按适用规定标识 AI 合成，不冒充、不误导。[模型与第三方声明](docs/sources.md)

如果喜欢这个声音，欢迎在作品简介里提一句 HachiMic 和作者的 B 站账号。

[架构](docs/adr.md) · [Agent 指南](docs/agents.md) · [数据与隐私](docs/usage.md#数据与权限) · [变更记录](CHANGELOG.md)
