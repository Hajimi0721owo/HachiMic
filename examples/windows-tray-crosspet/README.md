# Windows 托盘控制器与 CrossPet 桌宠联动示例

本目录分享一套在 Windows 11 上将 HachiMic 本地语音服务与桌面宠物（CrossPet）及双端 Agent（Antigravity / Codex）联动的实现方案，供参考与二次开发。

## 组件说明

- `tray/`：基于 .NET Framework 4.8、C# 5、WPF（零外部 DLL）编写的系统托盘程序 `HachiMicTray.exe`：
  - 按需启动与空闲回收 HachiMic 后台服务（默认空闲 600 秒自动停止释放显存）；
  - 仅监听 `127.0.0.1:18794`，校验 `Origin: https://crosspet.app`、`Host` 与 `X-HachiMic-Token`；
  - 提供静音开关、音量、语速与状态界面，以及 `--with-pet` 联动启动和 `--test-self` 离线自检。
- `crosspet-plugin/`：CrossPet 本地插件模板（`plugin.template.js`）与同步脚本（`sync-plugin.ps1`）。
  - 模板中的令牌占位符为 `__LOCAL_API_TOKEN__`，本机部署时需与 `local_api.token` 配对替换。
- `hooks/`：
  - `agy_voice_hook.py`：处理 `Stop` 事件的后台朗读钩子（支持播放互斥锁、内存音量缩放、去重状态隔离、多语种与情景路由）；
  - `agy_voice_config.example.json`：主配置示例；
  - `voice_by_language.example.json`：按 Agent 与语种/情景映射音色 ID 的示例（请填入你自己的音色 ID，也可通过可选字段 `scene_seeds` 指定特定音色的采样种子）。

## 构建与自检（Windows PowerShell）

```powershell
# 编译托盘（零警告、零错误，输出 tray\bin\HachiMicTray.exe）
powershell -NoProfile -ExecutionPolicy Bypass -File .\tray\build.ps1

# 离线自检（使用临时目录，不触碰真实配置）
.\tray\bin\HachiMicTray.exe --test-self | Out-Host

# 检查钩子脚本语法
python -I -m py_compile .\hooks\agy_voice_hook.py
```

## 令牌配对与部署提醒

1. 复制 `hooks/agy_voice_config.example.json` 为本机 `agy_voice_config.json`，按需填写 `voice_home`。
2. 首次运行托盘会自动生成 `local_api.token`（位于 `voice_home` 下）。将 `crosspet-plugin/plugin.template.js` 复制为本机插件副本，把 `__LOCAL_API_TOKEN__` 替换为实际令牌后再用 `sync-plugin.ps1` 同步到 CrossPet 插件目录。
3. **隐私与安全**：切勿提交或上传任何真实 `local_api.token`、已配对的 `plugin.js`、`.voice` 文件、原始参考录音、个人日志或包含用户名的本机绝对路径。

## 契约与目录约定

- **目录解耦**：可通过 `HACHIMIC_DIR` 指定含 `voice.cmd` 的仓库根目录，通过可选 `HACHIMIC_HOOK_DIR` 指定钩子/配置目录；未显式设置时自动识别示例布局 `examples/windows-tray-crosspet/hooks/` 与仓库根目录。
- **外部数据目录**：`voice_home` 必须位于源码仓库之外（留空时默认使用 `%LOCALAPPDATA%\HachiMic`）；若指向仓库内部，托盘和钩子均会拒绝写入。
- **空闲自动停服**：只有当 `/api/status` 显式返回布尔字段 `busy` 且为 `false` 时（例如配合 PR #14），托盘才允许空闲自动回收服务；字段缺失时不会冒险停服。
- **多语种路由**：非中文语种请求会校验后端 `studio.renders.SUPPORTED_LANGUAGES` 是否支持对应语种；未支持时显式跳过并记录日志，不会静默按中文合成。

## 实测环境

- Windows 11 x64、.NET Framework 4.8、Python 3.12、NVIDIA RTX 3060 Laptop GPU (6 GB)，`cuda-06` 配置。
- 实际外放与端到端桌宠触发需在登录用户会话内验证；未启用真实钩子时，`--test-self` 仅覆盖配置、鉴权与状态接口逻辑。
