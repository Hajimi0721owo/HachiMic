"""Windows examples. Use absolute paths and Python -I in the host configuration."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from examples.agent_read_aloud import antigravity, playback
from studio import settings


def codex(event):
    if (event.get("hook_event_name") != "Stop" or event.get("error")
            or event.get("agent_id") or event.get("agent_type")):
        return
    session, turn = event.get("session_id"), event.get("turn_id")
    text = event.get("last_assistant_message")
    if all(isinstance(s, str) and s.strip() for s in (session, turn, text)):
        return json.dumps(["codex", session, turn]), text


def background(cid, voice, chinese_only):
    # The App waits for its hook. Never pass text or a transcript path to the worker.
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
           "worker", "--voice", voice]
    if chinese_only:
        cmd.append("--chinese-only")
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, cwd=Path(__file__).resolve().parent,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    with process.stdin:
        process.stdin.write(json.dumps([cid, time.time()]).encode())


def hook(source, stream, voice, chinese_only):
    reply = None
    try:
        raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            return
        event = json.loads(raw.decode("utf-8"))
        if source == "worker":
            cid, when = event
            reply = antigravity.final_reply(cid, when)
        elif isinstance(event, dict):
            if source == "codex":
                reply = codex(event)
            elif source == "antigravity":
                cid = antigravity.conversation(event)
                if cid:
                    background(cid, voice, chinese_only)
        if reply:
            playback.narrate(*reply, voice, chinese_only)
    except Exception:
        # Hooks are observers. Never expose input, exception details or speech to the host.
        pass
    finally:
        if source != "worker":
            print("{}")


def dot_reply(line):
    match = re.fullmatch(rb"reply ([0-9A-Fa-f]{64}) ([A-Za-z0-9+/=]+)", line.strip())
    if match:
        try:
            return "dot:" + match[1].decode("ascii"), base64.b64decode(match[2], validate=True).decode()
        except ValueError:
            return None


def dot(sender, voice, chinese_only):
    exe = Path(os.environ["LOCALAPPDATA"]) / "HachiMic-Examples" / "DotReader.exe"
    if not exe.is_file() or not sender.strip() or not sender.isprintable():
        raise SystemExit("请先编译 DotReader 并指定发言者名称。")
    with subprocess.Popen([str(exe)], cwd=exe.parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          env={**os.environ, "HACHIMIC_DOT_SENDER": sender},
                          creationflags=subprocess.CREATE_NO_WINDOW) as reader:
        try:
            for line in reader.stdout:
                reply = dot_reply(line)
                if reply:
                    try:
                        playback.narrate(*reply, voice, chinese_only)
                    except (OSError, settings.StudioError, RuntimeError):
                        print("跳过本次朗读，请检查工作室和音频设备。", file=sys.stderr)
        finally:
            reader.stdin.close()
            try:
                reader.wait(timeout=2)
            except subprocess.TimeoutExpired:
                reader.terminate()
        if reader.returncode:
            raise SystemExit("Dot 读取器已停止，请核对编译结果与发言者名称。")


def main():
    parser = argparse.ArgumentParser(description="在已启动的本机 HachiMic 中朗读回复")
    parser.add_argument("source", choices=("codex", "antigravity", "dot", "worker"))
    parser.add_argument("--voice", required=True, help="kimi 或已授权的本机音色 ID")
    parser.add_argument("--chinese-only", action="store_true", help="跳过含英文或数字的分句")
    parser.add_argument("--sender", help="Dot 窗口中完整的发言者名称")
    args = parser.parse_args()
    if not settings.WINDOWS:
        parser.error("本示例需要 Windows。")
    if args.source == "dot":
        try:
            dot(args.sender or "", args.voice, args.chinese_only)
        except KeyboardInterrupt:
            pass
    else:
        hook(args.source, sys.stdin.buffer, args.voice, args.chinese_only)


if __name__ == "__main__":
    main()
