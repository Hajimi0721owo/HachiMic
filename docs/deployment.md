# 安装前先看这里

只想了解 HachiMic？阅读本页和[安装清单](install-plan.json)即可，无需运行脚本、登录或授予麦克风权限。清单中的依赖文件路径相对项目根目录。

## 选你需要的功能

**文字配音与声音复刻**适合做旁白、分句试听和导出字幕。可直接用随附的哈基米，或导入你有权使用的录音，手填录音原文。

**加装听写**可以自动填写录音原文，也能用语音提问。聊天需要接入自己的 Agent。只打字提问可以跳过听写。

| 设备 | 配音 · 下载 / 预留 | 配音加听写 · 下载 / 预留 |
| --- | ---: | ---: |
| Apple 芯片 Mac，已有 Python 3.12 和 uv | 4.70 / 8.30 GB | 4.94 / 8.54 GB |
| Apple 芯片 Mac，两个工具都缺 | 4.75 / 8.60 GB | 4.98 / 8.84 GB |
| Windows 11 x64 或 Windows 10 22H2 x64（19045，实验兼容），CPU | 2.85 / 4.57 GB | 3.11 / 4.86 GB |
| Windows 11 x64 兼容 NVIDIA，0.6B | 5.60 / 12.83 GB | 5.86 / 13.13 GB |
| Windows 11 x64 兼容 NVIDIA，1.7B | 7.63 / 14.86 GB | 7.89 / 15.16 GB |

以上是**没有缓存时的估算**，按十进制 GB 计。下载量含模型和依赖包，建议预留空间还包括运行环境与临时余量。源码、Windows 引导工具及 Python、重试流量另计。Mac 依赖约 155 MB 是一台 M5 解析软件包时的量级，实际版本、系统及缓存都会影响结果。Windows 为预览版，显卡驱动和可用显存会影响是否能加速。详细条件见 [Mac 手册](usage.md#apple-芯片-mac)和 [Windows 指南](windows.md)。

## Mac 缺少工具时

双击「安装声音工作室.command」或运行 `./voice setup`。先看两种方案的合计用量，再选功能，最后确认。取消不会下载。双击入口在安装完成后打开工作室。终端用户另用 `./voice open`。缺少 Python 也可用系统自带的 shell 和 plutil 阅读预算，若系统工具不支持，请先查阅[静态清单](install-plan.json)。

| 所缺工具 | 用途与来源 | 新增下载 |
| --- | --- | ---: |
| Python 3.12.16 | 运行工作室与推理环境。[Astral 的 Apple Silicon 独立发行包](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) | 22.89 MB |
| uv 0.11.26 | 建立隔离环境、安装依赖。[PyPI 的 macOS arm64 wheel](https://pypi.org/project/uv/0.11.26/#files) | 22.95 MB |

优先识别已有环境。都缺时按原始字节合计约 45.83 MB。工具放在数据目录的 `tools/python/` 和 `tools/bin/uv`，按[版本、链接、字节数与 SHA-256](../studio/catalog.json)核验后再解压使用。不使用远程安装脚本，不修改系统 Python、全局 PATH 或登录脚本。下载中断或校验失败会停下，重新预检后再试。不要绕过系统安全提示。

## 这会对我的电脑有什么影响

- 查看文档或清单不会安装任何东西。Mac 缺 Python 时只估算，不查模型缓存。有可用环境时，`plan` 查看设备、磁盘和已有文件，`doctor` 还会读取模型核对 SHA-256。单次调用只读检查一遍，即可在 `options` 中同时给出仅配音与加装听写两档预算，并在 `sources` 中汇总脱敏来源摘要。`VOICE_HOME` 必须设在源码目录之外（预检前直接拦截）。它们会读取工作室配置，不打开旧绑定的私人参考音。Windows 会查询本地 GPU 和驱动信息。
- 安装会联网，在当前用户下准备独立的 Python 环境和模型。通常不需要管理员权限，不会安装显卡驱动、创建开机启动项或操作 GitHub 账号。缺工具时先确认来源和体积。若出现额外提权、意外镜像或未说明的软件，暂停安装。
- 启动会在本机运行后台进程，默认仅监听 `127.0.0.1:8794`，端口可由 `VOICE_PORT` 改变。模型按需载入，会占用内存、处理器或显卡。关闭标签页后进程可能继续运行。
- 合成与听写在本机完成。启动旧工作室时可能读取原来绑定的参考音。新建音色需要确认授权，录制时才申请麦克风权限。接入 Agent 后，确认发送的文字可能由云端处理。仅用网页配音不需要接入 Agent。

## 下载来源和文件

| 内容 | 默认来源与核对办法 |
| --- | --- |
| Windows 启动工具 | 缺 uv 时从 PyPI 获取约 27 MB 的安装包，版本、URL 和摘要见[目录](../studio/catalog.json)。 |
| Windows Python 3.12 | uv 可复用已安装的解释器，缺少时可能从 [Astral 的 Python 发行包](https://github.com/astral-sh/python-build-standalone)下载。具体构建与体积取决于平台和 uv 版本，不包含在上表内。 |
| Mac 软件包 | [PyPI](https://pypi.org/) 上的 [8 个直接依赖](../requirements.txt)和 [42 个间接版本约束](../constraints-mac.txt)，仅使用预编译包。版本来自已运行的 Apple 芯片环境，未按每种 macOS 版本锁定文件摘要。两种方案都包含听写相关 Python 包。 |
| Windows 软件包 | [PyPI](https://pypi.org/) 和 [PyTorch](https://download.pytorch.org/whl/)。[公共依赖](../windows/common.txt)、[CPU](../windows/cpu.txt)、[CUDA](../windows/cu128.txt) 和[可选听写](../windows/asr.txt)按版本与摘要安装。 |
| 配音与听写模型 | 从 [Hugging Face](https://huggingface.co/) 获取。对照[模型名和固定版本](../studio/catalog.json)、[文件大小与 SHA-256](../studio/models.json)和[模型许可](sources.md)。仅配音模型可在确认后改用 [ModelScope](https://www.modelscope.cn/)，仍须通过同一份校验。 |

以上列出默认来源。环境变量可能改变包源，下载也可能跳转到分发节点。预检检测到自定义源环境变量时会在 `sources` 中提示需核对（不会输出自定义 URL、令牌或本地路径），`setup` 与普通 `install` 均不会静默放行未知的软件包下载源。希望逐项核对时，请 Agent 展开清单和依赖文件，检查实际来源，不要粘贴带凭证的地址。只接受完全确定的下载预算时，先停在预检，不要把估算当成流量上限。

## 用量、缓存与恢复

以 `doctor --json` 为准（一次返回 `options.speech` 与 `options.speech_and_dictation` 两档预算）。模型下载量会扣除已核验的文件和可尝试续传的部分。完整的外部模型目录只读复用，零散文件可能复制到应用目录，复制也占空间。会按顺序查找手动绑定、`VOICE_TTS_DIR`、`VOICE_ASR_DIR`、应用模型目录、Hugging Face（`HF_HUB_CACHE` / `HF_HOME`）和 ModelScope（`MODELSCOPE_CACHE`，兼容标准 `___` 目录转义命名及默认 `~/.cache/modelscope/hub`；指定 `MODELSCOPE_CACHE` 时与默认用户缓存隔离）。请只允许检查有权读取的缓存。

- `estimated_download_bytes` 合计模型和预估依赖下载量。Mac 还包含缺少的引导工具。Mac 已有匹配的包元数据时按零新增依赖估算。包缓存、索引更新和续传失败可能改变实际流量。
- `model_disk_bytes` 是模型预计新增空间，含复制。`recommended_free_bytes` 还计入环境及临时余量，和 `disk_free_bytes` 比较。这是建议预留空间，实际装完后占用会不同。共享缓存若在另一块磁盘也要留空间。
- 网络中断时，先复查用量，再按相同选项重试。存在未完成的文件时会尝试续传，服务器不支持时会从头下载。确认改用备用源后可在安装命令中加 `--source modelscope`，听写仍从 Hugging Face 下载。校验失败不要绕过检查。
- 首次安装已完成配音、仅听写模型失败时，可先打开工作室配音，之后带 `--with-asr` 重试。已有配置的升级失败会保留原方案。若失败发生在 Python 或依赖准备阶段，请先修复环境。
- 找不到预设或已有外部绑定时，先确认声音来源。不要自动切换到私人音色。参考[音色许可](../presets/LICENSE.md)和[旧绑定说明](adr.md#旧版外部音色)。

## 端口冲突或异常退出

- 同一份工作室使用相同的 `VOICE_HOME` 和 `VOICE_PORT`。要开第二份，选独立数据目录和空闲端口，后续命令也沿用这一对设置。始终用启动返回的 `first_url`，不要猜地址。
- 遇到冲突，先核对原来使用的目录和端口。首次校验可能较慢，等启动完成再查 `status`。旧服务无法通过新版校验时，用旧入口管理。不接管、关闭或删除其他任务的文件。
- 异常退出后若仍提示运行标记，先用活动监视器或任务管理器核对后台进程，检查所有曾使用的端口。仅凭一个端口无响应无法判断服务已停止。无法判定时保留原目录，改用独立目录和空闲端口。
- 只有本人确认该目录没有启动中或在用的工作室后，才将数据目录的 `control` 改名为未占用的本地备份名，再从原目录启动。不要打开、分享或提交该文件。保留原设置、录音与历史。

## 下次打开、停止和卸载

| 平台 | 打开 | 结束任务后停止 |
| --- | --- | --- |
| Mac | 双击「打开声音工作室.command」或 `./voice open` | 双击「停止声音工作室.command」或 `./voice stop` |
| Windows | 双击 `voice.cmd` 或 `.\voice.cmd open` | `.\voice.cmd stop` |

新装默认使用 Mac 的 `~/Library/Application Support/HachiMic` 或 Windows 的 `%LOCALAPPDATA%\HachiMic`。如果在同级的 `Voice Studio` 目录识别到旧工作室，会继续使用原目录，不自动迁移。设过 `VOICE_HOME` 时以它为准。双击安装时，确认前会显示实际数据目录。只删除源码不会卸载模型和运行环境。uv 也可能在用户级缓存和工具目录保存下载与 Python。

卸载前先停止服务，备份 `voices/`、`takes/`、`settings.json` 和已有的 `preset.local.json`。想保留音色与历史，可以只移走源码和应用专用的 `runtime/`、`runtimes/`、`models/`，还可移走本应用创建的 `tools/`，Windows 另有 `cache/`。先确认目录确属本应用且未指向外部位置。不要清除共享缓存、外部绑定文件、系统工具或原始录音。单独保存的试听和导出文件由你自行保留。
