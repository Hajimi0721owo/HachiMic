"""Small commands for people and Agent harnesses. --json never emits model logs."""
import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

from . import client, models
from .settings import (CATALOG, COMMAND, GREETING, HOME, LOCAL_PRESET, ROOT, URL, WINDOWS,
                       StudioError, config, runtime_path)


def parser():
    root = argparse.ArgumentParser(prog="voice", description="HachiMic 哈基麦 · 给你的 AI 一个声音。")
    commands = root.add_subparsers(dest="command")
    for name, title in {
        "check": "脱敏自检，默认不安装、不合成", "welcome": "选择配音方案并打开工作室",
        "plan": "估算组件下载量与空间", "doctor": "校验模型完整性", "install": "安装运行环境和所选模型",
        "bind": "只读引用本地模型", "start": "启动后台服务", "serve": "前台运行",
        "open": "打开浏览器", "status": "查看服务状态", "stop": "关闭服务并释放模型",
        "list": "列出可用音色", "verify": "真实合成并验证听写", "say": "配音并导出 WAV",
        "speak": "让指定音色说话", "batch": "按文稿批量配音", "transcribe": "听写 WAV",
        "listen": "接收网页对话输入", "reply": "在原对话中回应", "help": "查看使用方法",
    }.items():
        sub = commands.add_parser(name, help=title, description=title)
        sub.add_argument("--json", action="store_true", help="机器可读的输出")
        if name == "bind":
            kinds = ["tts", "asr"]
            if LOCAL_PRESET.is_file():
                kinds.append("kimi")
            sub.add_argument("kind", choices=kinds)
            sub.add_argument("path")
        if name in {"plan", "doctor", "install", "check"}:
            sub.add_argument("--profile", choices=CATALOG["profiles"], help="Windows 运行方案")
            sub.add_argument("--with-asr", action="store_true", help="加装听写模型")
        if name == "check":
            sub.add_argument("--install-runtime", action="store_true", help="仅在临时目录安装依赖并检查服务")
            sub.add_argument("--yes", action="store_true", help="确认安装临时运行环境")
            sub.add_argument("--voice", help="用获授权的音色合成四次欢迎语，报告耗时")
        if name == "install":
            sub.add_argument("--source", choices=["huggingface", "modelscope"], default="huggingface")
            sub.add_argument("--yes", action="store_true", help="已确认安装计划")
        if name == "serve":
            sub.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
        if name in {"say", "speak", "verify", "batch"}:
            sub.add_argument("--voice", required=WINDOWS, help="音色 ID，随附哈基米为 kimi，其他音色见 voice list")
        if name == "verify":
            sub.add_argument("--bundled", action="store_true", help="只允许随附哈基米，拒绝外部绑定")
            sub.add_argument("--out", help="保存本次欢迎语 WAV，不覆盖已有文件")
        if name in {"say", "speak", "batch"}:
            sub.add_argument("--speed", type=float, default=1.0)
            sub.add_argument("--seed", type=int)
            sub.add_argument("--out", required=name == "batch", help="输出路径，批量输出为 ZIP")
        if name in {"say", "speak"}:
            sub.add_argument("text", nargs="?")
        if name == "batch":
            sub.add_argument("script", type=Path)
            sub.add_argument("--gap", type=int, default=240, help="句间停顿毫秒")
            sub.add_argument("--takes", type=int, choices=[1, 2, 3], default=1)
        if name == "transcribe":
            sub.add_argument("file", type=Path)
        if name in {"listen", "reply"}:
            sub.add_argument("session")
            sub.add_argument("--timeout", type=int, default=90)
        if name == "reply":
            sub.add_argument("text", nargs="?")
            sub.add_argument("--turn", type=int, required=True)
            sub.add_argument("--listen", action="store_true")
        if name in {"say", "speak", "reply"}:
            sub.add_argument("--text-file", type=Path, help="从 UTF-8 文件读取，避免命令行转义")
    return root


def show_home_notice():
    print(f"数据目录：{HOME}")
    print("只删程序文件不会卸载模型和运行环境。清理前请先备份音色和历史，详见 docs/deployment.md。")


def show_plan(plan, source="huggingface", *, show_home=True):
    machine = plan["machine"]
    device = machine.get("chip", machine["arch"])
    if not WINDOWS and machine["supported"]:
        device = machine.get("chip", "Apple 芯片") + " Mac"
    print(f"HachiMic · {device}")
    if show_home:
        show_home_notice()
    if not machine["supported"]:
        print("此设备暂不支持配音，需要 Apple 芯片 Mac 或 Windows 11 x64。")
        return
    if WINDOWS:
        print(f"Windows 预览 · {plan['profile']} · 本地分段合成")
    elif plan["missing_tools"]:
        print(f"需补齐 {', '.join(plan['missing_tools'])}，约 {plan['tool_download_bytes']/1e6:.2f} MB"
              "（已计入合计）。请运行 ./voice setup 查看来源并确认。")
    print(f"预计下载约 {plan['estimated_download_bytes']/1e9:.2f} GB"
          f"（模型 {plan['model_download_bytes']/1e6:.1f} MB，依赖约 {plan['package_bytes']/1e6:.1f} MB）。")
    print(f"建议预留 {plan['recommended_free_bytes']/1e9:.2f} GB，当前可用 {plan['disk_free_bytes']/1e9:.2f} GB。")
    full = plan.get("options", {}).get("speech_and_dictation")
    if full and not any(item["optional"] and item["selected"] for item in plan["components"]):
        print(f"若加装听写（--with-asr）：预计下载约 {full['estimated_download_bytes']/1e9:.2f} GB，"
              f"建议预留 {full['recommended_free_bytes']/1e9:.2f} GB。")
    if plan["recommended_free_bytes"] > plan["disk_free_bytes"]:
        print("当前空间不足，请先释放空间或指定可复用的缓存。")
    if WINDOWS:
        print("未计安装工具和 Python 本体。")
    print("未计重试流量。缓存可能减少下载，续传失败可能增加下载。")
    for item in plan["components"]:
        state = "已校验" if item["verified"] else "待校验" if item["ready"] else "待准备"
        if item["selected"]:
            print(f"  {item['label']} · {state} · 需下载 {item['download_bytes']/1e6:.1f} MB")
        else:
            print(f"  {item['label']} · 未选择，本次不下载")
    if plan["preset_source"] == "external":
        print("发现旧音色绑定，未读取录音。试音前请确认授权。")
    elif plan["kimi"]:
        print("可直接用「预设音色1-哈基米」试音，无需麦克风。")
    else:
        print("预设不可用，请核对文件或自行导入已授权音色。")
    sources = plan.get("sources", {})
    if sources.get("custom_detected"):
        names = "、".join(sources.get("custom_env_vars", ()))
        print(f"检测到自定义下载源环境变量（{names}），未视为默认源；安装前请先核对或清除。")
    else:
        tts = "ModelScope" if source == "modelscope" else "Hugging Face"
        packages = "PyPI、PyTorch" if WINDOWS else "PyPI"
        print(f"默认依赖源 {packages}，配音模型来自 {tts}，可选听写来自 Hugging Face。")
    if not WINDOWS:
        print("Mac 两种方案均含听写依赖，只有选装听写才下载听写模型。")
    print("声音在本机处理。路径、来源与卸载见 docs/deployment.md。")


def welcome():
    if not WINDOWS or not sys.stdin.isatty():
        raise StudioError("双击 voice.cmd 交互安装。Agent 请使用 plan、doctor 和 install。")
    if not config().get("profile") or not runtime_path().is_file():
        machine = models.machine_info()
        if not machine["supported"]:
            raise StudioError("Windows 预览需要 Windows 11 x64。")
        print("HachiMic 哈基麦 · 选择配音方案")
        show_home_notice()
        print("1  普通电脑 · CPU 0.6B      2  NVIDIA · 1.7B      3  NVIDIA · 0.6B")
        choice = input(f"建议 {machine['recommended']}。输入序号，回车选建议，Q 退出  ").strip().lower()
        if choice == "q":
            return
        profile = {"": machine["recommended"], "1": "cpu-06", "2": "cuda-17", "3": "cuda-06"}.get(choice)
        if not profile:
            raise StudioError("未选择有效方案。")
        asr = input("加装听写，自动填写录音原文、支持语音提问？[y/N] ").strip().lower() == "y"
        chosen = models.plan(True, profile, asr)
        show_plan(chosen, show_home=False)
        if input("确认下载并安装所选组件？[y/N] ").strip().lower() != "y":
            return
        models.install(chosen)
    info = client.start()
    link = URL + ("/voices?new" if info["tts"] and not info["voices"] else "/")
    print(f"HachiMic 已启动  {link}    停止服务  {COMMAND} stop")
    webbrowser.open(link)


def generate(args, text, take=0, batch_info=None):
    payload = dict(voice=args.voice, text=text, speed=args.speed)
    if batch_info is not None:
        payload["batch"] = batch_info
    if args.seed is not None:
        payload["seed"] = args.seed + take
    if args.command == "speak":
        payload["temporary"] = True
    return client.render(payload)


def batch(args):
    doc = json.loads(args.script.read_text(encoding="utf-8"))
    rows = doc["lines"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 80:
        raise StudioError("每次请提供 1 到 80 句台词。")
    if not 0 <= args.gap <= 3000:
        raise StudioError("间隔范围为 0 到 3000 毫秒。")
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("tts"), str) or not 1 <= len(row["tts"].strip()) <= 300:
            raise StudioError("请为每句提供 1 至 300 字的 tts。")
        if not isinstance(row.get("sub", ""), str) or len(row.get("sub", "")) > 500:
            raise StudioError("每句字幕不超过 500 字。")
    key = secrets.token_hex(16)
    review = f"{URL}/?review={key}"
    print(f"试听与选段  {review}", file=sys.stderr)
    lines, results = [], []
    for index, row in enumerate(rows, 1):
        print(f"配音 {index}/{len(rows)}", file=sys.stderr)
        meta = dict(key=key, index=index-1, source=row.get("id", index),
                    length=len(rows), gap_ms=args.gap, sub=row.get("sub", ""))
        takes = [generate(args, row["tts"], n, meta) for n in range(args.takes)]
        chosen = min(takes, key=lambda item: len(item["warnings"]))
        lines.append(dict(id=chosen["id"], source=meta["source"], sub=meta["sub"]))
        results.append(dict(line=row.get("id", index), selected=chosen["id"], takes=takes))
    bundle = client.request("export", dict(format="zip", gap_ms=args.gap, lines=lines), binary=True)
    return dict(file=client.write_new(args.out, bundle), review=review, lines=results)


def execute(args):
    command = args.command
    if command == "welcome":
        return welcome()
    if command == "check":
        from .diagnostics import check
        return check(args)
    if command in {"plan", "doctor"}:
        return models.plan(command == "doctor", args.profile, args.with_asr)
    if command == "bind":
        models.bind(args.kind, args.path)
        return {"verified": True, "bound": args.kind}
    if command == "install":
        if WINDOWS and args.yes and not args.profile:
            raise StudioError("确认安装时请明确指定 --profile。")
        chosen = models.plan(True, args.profile, args.with_asr)
        if not chosen["machine"]["supported"]:
            raise StudioError("此设备暂不支持配音，需要 Apple 芯片 Mac 或 Windows 11 x64。")
        if not args.yes:
            if args.json:
                raise StudioError("请先查看 doctor --json，得到明确确认后再用 --yes 安装。")
            show_plan(chosen, args.source)
            if not sys.stdin.isatty() or input("按指定选项继续安装？[y/N] ").lower() != "y":
                raise StudioError("未确认安装。")
        models.install(chosen, args.source)
        return models.plan(True, args.profile, args.with_asr)
    if command == "serve":
        runtime = runtime_path()
        if not runtime.is_file():
            raise StudioError(f"请先执行 {COMMAND} plan 和 {COMMAND} install。")
        if not Path(sys.prefix).samefile(runtime.parents[1]):
            worker = [str(runtime), "-I", "-Bu", "-X", "utf8", str(ROOT / "launcher.py"), "serve"]
            if args.open:
                worker.append("--open")
            if WINDOWS:
                child = subprocess.Popen(worker)
                while True:
                    try:
                        code = child.wait()
                        break
                    except KeyboardInterrupt:
                        continue
                sys.exit(code)
            os.execv(runtime, worker)
        from .server import run
        return run(open_browser=args.open)
    if command == "stop":
        return client.stop()
    if command == "status":
        return dict(url=URL, **client.request("status"))
    if getattr(args, "out", None) and Path(args.out).expanduser().exists():
        raise StudioError("目标文件已存在，请换个文件名。")
    if command in {"say", "speak", "reply"}:
        if args.text_file:
            if args.text is not None:
                raise StudioError("请在直接输入和 --text-file 中选择一种。")
            if str(args.text_file) == "-":
                if sys.stdin.isatty():
                    raise StudioError("请通过 UTF-8 标准输入提供文稿。")
                args.text = sys.stdin.buffer.read(8192).decode("utf-8-sig").strip()
            else:
                args.text = args.text_file.read_text(encoding="utf-8-sig").strip()
        if args.text is None and command != "reply":
            args.text = GREETING
        if not args.text:
            raise StudioError("请输入文字。")
    if command == "verify" and args.bundled and "kimi" in config():
        raise StudioError("发现外部绑定，未启动试音。请先与用户确认声音来源。")
    info = client.start()
    if command in {"open", "start"}:
        first = URL + ("/voices?new" if info["tts"] and not info["voices"] else "/")
        if command == "open":
            webbrowser.open(first)
        return dict(url=URL, first_url=first, tts=info["tts"], asr=info["asr"], voices=info["voices"],
                    preset_source=info.get("preset_source", "unknown"),
                    profile=info.get("profile"), delivery=info.get("delivery"))
    if command == "list":
        return info["voices"]
    if command == "transcribe":
        return client.transcribe(args.file.read_bytes())
    if command in {"verify", "say", "speak", "batch"}:
        voices = info["voices"]
        if not info["tts"]:
            raise StudioError(f"请先安装配音模型，查看 {URL}/setup 。")
        if not voices:
            raise StudioError(f"请先在 {URL}/voices?new 录制或导入已授权音色，试听并保存。")
        # Never choose a personal recording implicitly.
        if args.voice is None and not WINDOWS:
            args.voice = next((item["id"] for item in voices
                               if item["id"] == "kimi" and item.get("preset")), None)
        if not any(item["id"] == args.voice for item in voices):
            raise StudioError(f"请用 {COMMAND} list --json 查看音色，再用 --voice 音色ID 指定已授权的声音。")
    if command == "verify":
        if args.bundled and (args.voice != "kimi" or info.get("preset_source") != "bundled"):
            raise StudioError("无法确认随附预设，未试音。请先核对旧绑定或服务版本。")
        return client.check(info, args.voice, output=args.out, bundled=args.bundled)
    if command in {"say", "speak"}:
        result = generate(args, args.text)
        data = client.audio(result["id"])
        if args.out:
            result["file"] = client.write_new(args.out, data)
        elif command == "say":
            result["file"] = str(HOME / "takes" / (result["id"] + ".wav"))
        if command == "speak" and WINDOWS:
            import winsound
            try:
                winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            except RuntimeError as error:
                raise StudioError("外放失败，请检查播放设备或在网页试听。") from error
        elif command == "speak":
            with tempfile.TemporaryDirectory() as folder:
                sample = Path(folder) / "speech.wav"
                sample.write_bytes(data)
                subprocess.run(["afplay", str(sample)], check=True)
        return result
    if command == "batch":
        return batch(args)
    if command in {"listen", "reply"}:
        return client.bridge(args)


def main():
    os.umask(0o077)
    root = parser()
    args = root.parse_args()
    if not args.command or args.command == "help":
        root.print_help()
        print(f"\n例子  {COMMAND} plan --json   ·   {COMMAND} open   ·   {COMMAND} list")
        print(f'      {COMMAND} say "你好呀" --voice kimi --out hello.wav')
        if not WINDOWS:
            print("Mac 安装引导  ./voice setup   ·   查看来源和用量后确认")
        print("更多帮助  docs/agents.md")
        return
    try:
        result = execute(args)
        if result is None:
            return
        if not args.json and args.command == "install":
            print(f"安装完成。运行 {COMMAND} open 打开工作室，{COMMAND} stop 停止服务。")
        elif not args.json and args.command in {"plan", "doctor"}:
            show_plan(result)
        elif not args.json and args.command in {"open", "start"}:
            print(f"HachiMic 已启动  {result['first_url']}    帮助  {COMMAND} help")
        else:
            print(json.dumps(result, ensure_ascii=False, indent=None if args.json else 2))
    except (StudioError, OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError) as error:
        message = str(error)
        if args.command == "check" and not isinstance(error, StudioError):
            message = "自检失败，请核对访问权限、可用空间及本地配置。"
        if args.json:
            print(json.dumps({"error": message}, ensure_ascii=False))
        else:
            print(f"HachiMic · {message}", file=sys.stderr)
        sys.exit(1)
