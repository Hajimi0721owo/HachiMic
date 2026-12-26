<p align="center">
<picture>
  <source media="(prefers-reduced-motion: reduce) and (max-width: 540px)" srcset="docs/cover-mobile.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/cover.png">
  <source media="(max-width: 540px)" srcset="docs/cover-mobile.webp">
  <img src="docs/cover.webp" width="100%" alt="HachiMic · Give your AI a voice.">
</picture>
</p>

<h3 align="center">HachiMic · Your Local Voice Studio</h3>

<p align="center">
  <a href="README.md">中文</a> | <strong>English</strong>
</p>

<p align="center">Clone voices and dub line by line in your browser, or connect your AI agent via CLI so it can generate speech and talk back locally.</p>

<p align="center">
  <a href="#let-your-agent-install-it"><strong>Agent</strong></a> · <a href="#manual-setup">Setup</a> · <a href="#line-by-line-dubbing">Dubbing</a> · <a href="#ai-voice-chat">Chat</a>
</p>

## Let Your Agent Install It

Send this prompt to any AI agent that can run commands on your machine. Standalone web dubbing requires no AI account or API key.

```text
Please install Hajimi0721owo/HachiMic on this machine.
Follow AGENTS.md to check whether this computer can run it
locally for free (no need to narrate reading the docs).
Briefly tell me where data will be stored, free disk space,
the download and disk budget for TTS-only vs TTS + ASR,
and the download sources, then wait for my confirmation.
Once confirmed, install, start the studio, and save one test WAV
using the bundled Hajimi preset, then send me the URL and
start/stop commands.
Keep all audio local—do not use private voices, open the mic,
or auto-play audio.
```

[Deployment impact, download sources & uninstall (ZH)](docs/deployment.md) · [Install manifest](docs/install-plan.json)

<p align="center">
  <img src="docs/for-ai.svg" width="100%" alt="Send one prompt to your local agent to inspect hardware, confirm budget, install, and verify local synthesis.">
</p>

## Manual Setup

Download and extract the full source archive. Setup shows the data directory before you confirm. Fresh installs default to `HachiMic`, while existing studios keep `Voice Studio`. Deleting only the extracted folder preserves your models and voices. [Paths & uninstall guide (ZH)](docs/deployment.md#下次打开停止和卸载)

**Upgrading an existing studio**　Let active jobs finish, exit the reader and stop the studio from the old folder. Extract the new version to a separate folder and start it with the same data directory and port, including any custom `VOICE_HOME` and `VOICE_PORT`. Keep `voices/`, `takes/` and your settings to retain custom voices and dubbing history. If you tried the reader, update it alongside the studio and check the script path in your project's Stop hook. Temporary WAV files left by earlier reader builds are kept untouched.

The table below lists TTS models only. Voice input and automatic transcription require an extra **~240 MB** ASR model. [Full download & disk budget including runtime dependencies (ZH)](docs/deployment.md#选你需要的功能)

| Platform | Synthesis Backend | Model Size |
| :--- | :--- | ---: |
| [Apple Silicon Mac](docs/usage.md#apple-芯片-mac) | MLX 1.7B | 4.54 GB |
| [Windows 11 x64](docs/windows.md) Preview | CPU or CUDA 0.6B | 2.52 GB |
| [Windows 10 22H2 x64](docs/windows.md) Experimental · 19045 | CPU 0.6B | 2.52 GB |

<details>
<summary><strong>Mac</strong>　Double-click <code>安装声音工作室.command</code></summary>

You can check the hardware and download budget even without Python or `uv` installed. Missing tools are installed into the studio's isolated directory only after you confirm. Double-clicking opens the web studio automatically, or you can run from the terminal:

```sh
./voice plan
./voice doctor
./voice setup
./voice open
```

- Add `--with-asr` for automatic reference-audio transcription and voice input. Preflight shows both budgets at once; pass `--with-asr` on install or pick option 2 in interactive setup.
- Mac uses Qwen3-TTS 1.7B. If Hugging Face is slow from your network, pass `--source modelscope` to `install` to download Qwen weights from ModelScope (the ASR model still downloads from Hugging Face).

[Disk budget and cache settings (ZH)](docs/deployment.md#用量缓存与恢复)

</details>

<details>
<summary><strong>Windows</strong>　Double-click <code>voice.cmd</code></summary>

Check hardware compatibility even before installing Python. Standard PCs can start with CPU 0.6B; Windows 11 users with compatible NVIDIA GPUs can try CUDA 0.6B (with built-in CUDA Graph acceleration). Both share the same model size; runtime dependencies are counted separately. [Windows quickstart (ZH)](docs/windows.md)

</details>

<details>
<summary><strong>Tested Hardware</strong>　Verified machines & current limits</summary>

- **Mac**　Verified MLX 1.7B synthesis, transcription, per-line export, and local CLI replies on Apple M5 (16 GB).
- **Windows 10**　Community report only, 22H2 x64 build 19045 with CPU 0.6B. CUDA, older builds and end-to-end installation remain unverified.
- **Windows CPU**　Verified 0.6B short-sentence synthesis and export on Windows Server 2025 x64. Standard Windows 11 laptops are not benchmarked yet.
- **Windows NVIDIA**　Verified 0.6B CUDA Graph acceleration, streaming preview, interruption, and export on Windows 11 with RTX 3060 Laptop (6 GiB). Windows 1.7B and other GPUs remain untested.

End-to-end online cold installs and physical mic/speaker setups still vary by machine. Intel Macs and Windows ARM are not supported yet. [Validation log & reproduction steps (ZH)](docs/validation.md)

</details>

## Line-by-Line Dubbing

Type a line in **Text Dubbing**, pick the bundled **Preset Voice 1 - Hajimi (`预设音色1-哈基米`)**, and click generate to download a WAV. To clone your own voice, [record or import](docs/import-mobile.png) an authorized 3–20 second clean single-speaker clip, verify its transcript, and save.

<picture>
  <source media="(prefers-reduced-motion: reduce) and (max-width: 520px)" srcset="docs/review-mobile.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/review.png">
  <source media="(max-width: 520px)" srcset="docs/mobile.gif">
  <img src="docs/studio.gif" width="100%" alt="Edit only the first line and re-synthesize while keeping the second line untouched.">
</picture>

<p align="center"><sub>Re-synthesizes only the edited first line while keeping the second line intact. Demo is muted and time-compressed.</sub></p>

1. **Pick the best take**　Import the [two-line example](docs/example.json), generate two takes per line, and audition A vs. B side by side.
2. **Retake one line**　Leave a 2-second pause for background sound and rewrite only the opening line—nothing else needs re-rendering.
3. **Separate reading & subtitles**　Keep spoken pronunciation distinct from on-screen subtitles (e.g. spoken words vs. `2027`), then export the full WAV, per-line WAVs, SRT subtitles, and script in one click.

<p align="center">
  <img src="docs/timeline.svg" width="100%" alt="Line-by-line dubbing workflow: A/B takes, single-line retake with pause insertion, and separate pronunciation/subtitle export.">
</p>

[Full UI screenshot](docs/review.png) · [User guide (ZH)](docs/usage.md) · [Demo verification (ZH)](docs/validation.md#首页演示复测)

<details>
<summary>Generate takes from the CLI, then review in the browser</summary>

First open the `first_url` returned by `start`. The example below explicitly uses the bundled Hajimi preset (`preset_source=bundled`); pick a different output path if the file already exists. If a legacy external binding is detected, verify authorization before synthesizing. See [Windows first test (ZH)](docs/windows.md#给本机-agent) for PowerShell syntax.

```sh
./voice start --json
./voice list --json
./voice verify --voice kimi --bundled --out ~/Hi.wav --json
```

Play the WAV path returned in `file`. Once satisfied, generate batch candidates:

```sh
./voice batch docs/example.json --voice kimi --takes 2 --out narration.zip --json
```

Open the returned `review` URL to compare takes, and re-export from the web UI after any changes. Run `./voice stop` (or `.\voice.cmd stop`) when done to release the model from memory. [More CLI commands & data management (ZH)](docs/usage.md#命令行配音)

</details>

## AI Voice Chat

Click **Connect my AI** (`接入我的 AI`) and paste the session command into any agent that can run local commands and wait for replies. Once **AI is listening** appears, send a message. Press <kbd>Esc</kbd> anytime to interrupt playback and immediately follow up.

<picture>
  <source media="(max-width: 520px)" srcset="docs/conversation-mobile.png">
  <img src="docs/conversation.png" width="100%" alt="Two-turn local AI voice chat demo with follow-up editing.">
</picture>

<p align="center"><sub>Voice playback is synthesized locally from your connected agent's text replies. <a href="docs/agents.md#让当前会话开口">Setup steps (ZH)</a></sub></p>

Speech synthesis and transcription run 100% locally on your machine. Replies come from whichever agent you connect, so the text you explicitly send may be processed by a cloud model. Multi-turn voice chat depends on your agent's local tool and blocking-wait support.

<p align="center">
  <img src="docs/privacy.svg" width="100%" alt="Local privacy boundary: voice recordings, voiceprints, and local synthesis never leave your computer; only confirmed chat text crosses to your AI agent.">
</p>

Safari waits for the complete reply. If autoplay is blocked, click the speaker next to the message. We verified cancellation, interruption and replay in Safari 26.3 on Mac using a pre-generated WAV. Mobile devices remain untested for this release.

The [experimental Codex reader (ZH)](docs/codex-voice.md) is **off by default**. You can authorize one session in one project for up to 15 minutes. Only short final replies starting with `朗读：` are eligible. Model preloading and streaming are separate opt-ins. Filters can miss private details, so use it only in non-sensitive sessions.

On Apple Silicon, MLX 1.7B delivered audio to an in-memory receiver before synthesis finished for both a first and a follow-up reply. On Windows 11 the bundled voice may need the full reply before playback. Native Stop hook triggering and listening quality with the new reader remain unverified.

## Community contributions

Thank you to the people whose reports and proposals informed our own implementations. We wrote the changes independently without merging these three pull requests.

- [@tiramisu-sama](https://github.com/tiramisu-sama) · [#1](https://github.com/Hajimi0721owo/HachiMic/pull/1) reported silent Safari playback and proposed a compatibility fix.
- [@Laolai66](https://github.com/Laolai66) · [#4](https://github.com/Hajimi0721owo/HachiMic/pull/4) proposed Windows 10 support and reported CPU 0.6B results on 22H2 x64.
- [@vvv017](https://github.com/vvv017) · [#5](https://github.com/Hajimi0721owo/HachiMic/pull/5) proposed Windows read-aloud workflows for Codex, Dot and Antigravity.

You’re welcome to clarify your credit or test setup in a README-only PR. This is optional and separate from GitHub’s Contributors list.

## Community tips · Hear task results on Windows

In [documentation PR #7](https://github.com/Hajimi0721owo/HachiMic/pull/7), [vvv017](https://github.com/vvv017) shared a tip for the [community workflow in #5](https://github.com/Hajimi0721owo/HachiMic/pull/5). Give Codex, Dot, and Antigravity distinct voices. Ask each one to **summarize the outcome in one sentence and put commands, file paths, and error logs in fenced code blocks**. When you hear “One test failed, so hold off on the release,” the voice tells you which window to switch back to for details.

The Codex example in this workflow takes the final reply from the `Stop` event, skips fenced code blocks, and sends the remaining text to HachiMic for local playback. The player checks each audio segment it receives. If a segment fails the check, the player asks HachiMic to regenerate it once and skips it if the second attempt also fails.

**These community scripts are not bundled with HachiMic.** The [experimental reader (ZH)](docs/codex-voice.md) included in v0.4.0 supports only Codex. It reads short, single-line final replies starting with `朗读：` and skips the entire reply if it contains code or spans multiple lines.

## License & Voice Rights

**[Apache-2.0](LICENSE)** applies to HachiMic's own source code. Terms for the four bundled Hajimi reference recordings and transcripts are detailed in [presets/LICENSE.md](presets/LICENSE.md).

You are welcome to use Hajimi's voice in videos, podcasts, and other creative works (including monetized content). We would really appreciate a shout-out to HachiMic and the original creator's Bilibili account in your description!

**Selling voice packs, paywalling access to this voice, or offering paid synthesis / voice-over services requires our prior written consent.** Permissions already granted under earlier versions remain unaffected.

Only clone voices of yourself or speakers who have given explicit permission. Follow applicable AI-disclosure rules and never impersonate or mislead.

---

<p align="center">
  <strong>Want the same Windows speedup in your own Python project?</strong>
  <br>
  <a href="https://github.com/Hajimi0721owo/qwen3-tts-turbo/blob/main/README_EN.md"><strong>Qwen3-TTS Turbo</strong></a>
  <br>
  <sub>Built into HachiMic on compatible Windows GPUs—no separate install needed.</sub>
</p>

<p align="center">
  <a href="docs/agents.md">Agent Guide</a> · <a href="docs/usage.md#数据与权限">Privacy</a> · <a href="docs/sources.md">Sources</a> · <a href="docs/adr.md">Architecture</a> · <a href="CHANGELOG.md">Changelog</a>
</p>
