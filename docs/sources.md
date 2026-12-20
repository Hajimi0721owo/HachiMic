# 代码许可、声音与第三方素材

## 代码许可

HachiMic 仅将本项目有权授权的自有代码按 [Apache License 2.0](../LICENSE) 提供。第三方代码、模型权重、录音、音色、图像和其他素材的权利各自独立。依赖与图标的许可和归属见下表。

## 声音的来源与使用范围

哈基米的初始音色源于 [Qwen3-TTS VoiceDesign](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign) 的文字描述设计。后续使用 [Qwen3-TTS Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) 参考已有语音合成口播，再从口播中选取样本。使用这些样本无需安装 VoiceDesign。

「预设音色1-哈基米」使用 4 秒的默认参考音。另有三段口播可按需导入。[四段 WAV 和同名逐字稿](../examples/references/README.md)的使用范围见[录音与配文许可](../presets/LICENSE.md)。本版许可允许作品获益，出售音色素材、收费合成或代配须另获书面同意。已有授权不受影响。模型许可与这些素材的许可各自独立。仓库不含声纹向量、模型权重或其他个人录音。

自建音色请使用本人或已有明确授权的单人录音。保存前需确认授权并合成试听。公开成品、商业使用、转交录音或允许他人继续复刻，请分别核实授权范围。按适用规定标识 AI 合成内容，不得冒充他人或误导听众。

已有本地绑定见[兼容说明](adr.md#旧版外部音色)。

## 模型和依赖

| 工件 | 查核来源 | 本项目处理 |
| --- | --- | --- |
| Qwen3-TTS 1.7B Base | [官方模型卡](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) · Apache-2.0 | 从外部读取或由用户选择下载，校验 10 个文件 |
| Qwen3-TTS 0.6B Base | [官方模型卡](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) · Apache-2.0 | Windows 预览的 CPU 和小显存方案，校验 10 个文件 |
| Windows 推理依赖 | [Qwen 官方 SDK](https://github.com/QwenLM/Qwen3-TTS)、[PyTorch](https://pytorch.org/get-started/previous-versions/#v2100)、[uv](https://docs.astral.sh/uv/) | 用户确认后从官方索引安装，仓库只带版本及文件摘要。详见 [Windows 说明](windows.md) |
| Qwen3-TTS 1.7B VoiceDesign | [官方模型卡](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign) · Apache-2.0 | 哈基米的初始音色设计，使用随附参考音时无需安装 |
| SenseVoiceSmall INT8 | [原模型](https://huggingface.co/FunAudioLLM/SenseVoiceSmall)、[模型协议](https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE)、[转换说明](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html) | 可选，使用 Alibaba Group 的 SenseVoiceSmall，由 sherpa-onnx 转换。保留来源、作者与模型名称，按模型协议核对用途 |
| MLX Audio | [上游项目](https://github.com/Neywa-Labs/mlx-audio) | Python 依赖，使用其 Qwen3-TTS 推理能力 |
| Tabler Icons 3.44.0 | [上游项目](https://github.com/tabler/tabler-icons)、[随附 MIT 许可](../web/art/TABLER-LICENSE.txt) | 选取矢量图标组成离线 sprite |

[catalog.json](../studio/catalog.json) 指定模型仓库和固定快照，并记录 Windows 各推理方案对应的设备、模型和运行环境。当前使用 [Qwen3-TTS 1.7B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base/tree/fd4b254389122332181a7c3db7f27e918eec64e3)、[Qwen3-TTS 0.6B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base/tree/5d83992436eae1d760afd27aff78a71d676296fc) 和 [SenseVoiceSmall INT8](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/tree/2365baeacb507f821a0c8120fcee3d484dba7a07)。

[models.json](../studio/models.json) 按模型列出所需文件的相对路径、字节数和 SHA-256 校验值。选择替代下载源时，文件也须通过同一份清单的校验。

若未来随包分发模型或第三方运行时，应另行审查各工件的再分发条款、[Apache 2.0 第 4 节](https://www.apache.org/licenses/LICENSE-2.0#redistribution)及相应的声明文件。

## 视觉素材

0.2 使用[新生成的 12 张场景封面与一张录音棚封面](covers.md)。图像经本地编码后从网页目录加载，不会向图片服务传送文稿或声音。标志和补充控件图标为项目原创图形。

首页声环动画由程序绘制，分句演示来自[工作室实录](validation.md#首页演示复测)。演示界面的图标沿用上列 Tabler Icons 声明。工作室与对话截图使用随附的哈基米预设，分句动图使用程序生成的测试信号。
