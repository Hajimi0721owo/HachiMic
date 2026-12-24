# Windows 上自动朗读 Agent 回复

任选一个入口即可。朗读只在 HachiMic 已经运行时生效，无须在工作室打开对话页。示例使用 Windows 11 x64 和工作室的 Python 3.12。只有 Dot 需要编译 C# 读取器。

| 入口 | 读取范围 | 如何停用 |
| --- | --- | --- |
| Codex | 已启用钩子的项目中，主会话 `Stop` 事件自带的最后一条回复。忽略会话记录路径。 | 移除新增的 `Stop` 项目，重新加载钩子 |
| Antigravity App | Gemini 主会话结束时，读取对应本机记录的尾部，查找已完成的模型回复 | 关闭 `hachimic-read-aloud` 或移除该项，重新加载钩子 |
| Dot | 当前前台的 ChatGPT 桌面窗口中，你发言后指定发言者的新回复 | 在运行脚本的终端按 Ctrl+C |

停用钩子只影响后续回合，已经开始的朗读可能继续。处理敏感信息或共享扬声器前先停用。过滤规则无法识别所有私密内容。

## 选择音色

按照 [Windows 指南](../../docs/windows.md) 安装并启动工作室。从 HachiMic 源码根目录打开 PowerShell，核对音色和路径。

```powershell
.\voice.cmd status --json
.\voice.cmd list --json
$py = Join-Path $env:LOCALAPPDATA 'HachiMic\tools\cli\Scripts\python.exe'
$dir = (Resolve-Path '.\examples\agent_read_aloud').Path
$script = Join-Path $dir 'read_aloud.py'
$voice = 'kimi'
```

- `kimi` 仅接受 `preset_source` 为 `bundled` 的随附预设。其他音色请核对名称后，填入本人或已授权的本机音色 ID。各入口可以选择不同音色，不会自动换声。
- 如果安装目录不同，请调整 `$py`。自定义 `VOICE_HOME` 或 `VOICE_PORT` 时，运行钩子的宿主也应继承相同环境。脚本沿用工作室客户端的实例校验。
- 默认保留英文和数字。以下命令加上了可选的 `--chinese-only`。输入「我改好了，支持 Windows 11，你再试试。」时，只会听到「我改好了，你再试试。」去掉该参数即可恢复默认行为。

## Codex 和 Antigravity

在上面的 PowerShell 窗口生成两段**仅供复制**的 JSON。脚本路径必须是自己信任的绝对路径。只将需要的片段合并到对应项目的本地设置，保留原有钩子。请勿提交含个人路径或音色 ID 的配置。

```powershell
$cmd = '"{0}" -I -B -X utf8 "{1}" {2} --voice {3} --chinese-only'
$codex = $cmd -f $py.Replace('\','/'), $script.Replace('\','/'), 'codex', $voice
$gemini = $cmd -f $py.Replace('\','/'), $script.Replace('\','/'), 'antigravity', $voice
@{hooks=@{Stop=@(@{hooks=@(@{type='command'; command=$codex; async=$true; timeout=1800})})}} | ConvertTo-Json -Depth 8
@{'hachimic-read-aloud'=@{enabled=$true; Stop=@(@{type='command'; command=$gemini; timeout=5})}} | ConvertTo-Json -Depth 8
```

1. **[Codex](https://developers.openai.com/codex/hooks/)** 使用第一段。把 `hooks.Stop` 的数组项追加到可信项目的 `.codex/hooks.json`，核对命令后在宿主中批准。保留 `async`，让朗读在后台进行。没有 `last_assistant_message` 时跳过，不尝试读取文件。
2. **[Antigravity App](https://antigravity.google/docs/hooks/)** 使用第二段。把 `hachimic-read-aloud` 加到可信工作区 `.agents/hooks.json` 的顶层。需要原生 `Stop` 事件带有 `rootConversationId`。后台进程只收到会话 ID、时间和朗读选项，不接受事件提供的文件路径。它从 `~/.gemini/antigravity/brain/<会话 ID>/.system_generated/logs/transcript.jsonl` 末尾读取最多 1 MiB。文件过期、存在链接、回合状态不明或记录格式不符时会漏读。未适配 CLI 和独立 IDE。

没有配置文件时可以创建对应目录并使用该段完整 JSON。重载后，在启用的项目中请 Agent 回复「今天的天气很好。」。移动源码目录后需更新命令路径。

## Dot

在同一 PowerShell 窗口执行。编译产物保存在本机的 `HachiMic-Examples` 目录，重新编译前先退出已有读取器。

```powershell
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$flags = @('/nologo','/target:exe','/optimize+','/platform:x64','/codepage:65001',
           "/r:$fw\WPF\UIAutomationClient.dll","/r:$fw\WPF\UIAutomationTypes.dll","/r:$fw\WPF\WindowsBase.dll")
$out = Join-Path $env:LOCALAPPDATA 'HachiMic-Examples'
[void][IO.Directory]::CreateDirectory($out)
& "$fw\csc.exe" @flags "/out:$out\DotReader.exe" "$dir\DotReader.cs"
if ($LASTEXITCODE) { throw 'DotReader build failed' }
```

将发言者名称替换为窗口中的完整名称，然后启动。

```powershell
& $py -I -B -X utf8 $script dot --voice $voice --sender '发言者名称' --chinese-only
```

把 Microsoft Store 版 ChatGPT 的 Dot 对话放在前台，确保至少一条已有消息可见。等待读取器建立基线，再发送新消息。读取器通过 Windows UI Automation 匹配进程、对话布局和发言者，等待正文稳定约 1.5 秒。不会点击、滚动、还原窗口或访问系统通知。切换窗口会重置基线。消息滚出视野、回复耗时超过三分钟或应用界面变化都可能造成漏读。

## 播放和隐私边界

- 跳过常见代码块、表格、路径和疑似凭据行。原始回复超过 32,768 字符或过滤后超过十段时整则跳过，每段最多 120 字符。
- 三个入口共用 `VOICE_HOME` 下的 `agent-read-aloud.lock`。文件仅保留最近 32 个去重摘要，不写回复正文。另一入口正在播放时会跳过重叠请求。
- 通过本机客户端请求临时配音，不写入配音历史。遇到工作室的质量警告、格式或时长异常、静音、削波或持续强噪声时，重新生成一次，仍异常就略过该段。读音核对需要可用的听写模型。繁简差异可能误触发警告，检查也可能漏掉异音。
- 无声时先核对服务、音色、钩子路径与项目授权。钩子发生错误也只返回空 JSON 对象，避免把原文或错误详情带回对话。

## 离线检查

从仓库根目录执行。以下命令沿用上面的变量，使用临时记录、模拟播放器和合成的窗口状态，不读取真实窗口或启动模型。

```powershell
& $py -E -s -B -X utf8 -m unittest discover -s tests -p 'test_read_aloud*.py'
& "$fw\csc.exe" @flags /main:DotReaderTests "/out:$out\DotReaderTests.exe" "$dir\DotReader.cs" "$dir\DotReaderTests.cs"
if ($LASTEXITCODE) { throw 'Test build failed' }
& "$out\DotReaderTests.exe"
```
