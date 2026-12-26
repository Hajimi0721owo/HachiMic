"""Opt-in Codex Stop example. Run with an absolute Python path and -I -B."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import sys
import time

if __name__ == "__main__":
    if not sys.flags.isolated:
        sys.exit("请使用可信 Python 的 -I -B 参数启动。")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio import client
from studio.reading import TTL, is_digest, safe_text
from studio.reader_stream import play_checked, stream_turn

LIMIT = 65536
MARKER = "朗读："
IDENTIFIER = re.compile(r"[a-zA-Z0-9_-]{1,128}")
STOP_FIELDS = {
    "hook_event_name", "cwd", "session_id", "turn_id", "last_assistant_message",
    "stop_hook_active", "permission_mode", "transcript_path", "model",
}


def fingerprint(*parts):
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def scope_for(session):
    if not isinstance(session, str) or not IDENTIFIER.fullmatch(session):
        raise ValueError
    home = os.environ.get("VOICE_HOME", "").strip()
    if home and not Path(home).is_absolute():
        raise ValueError
    return fingerprint("codex", os.getcwd(), session)


def unique_object(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def forward(source):
    raw = source.read(LIMIT + 1)
    if len(raw) > LIMIT:
        return
    event = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    if not isinstance(event, dict) or event.keys() - STOP_FIELDS:
        return
    if event.get("hook_event_name") != "Stop" or event.get("stop_hook_active") is not False:
        return
    # Compare strings only. Never open a payload path or follow a network share.
    if event.get("cwd") != os.getcwd():
        return
    scope = scope_for(event.get("session_id"))
    turn = event.get("turn_id")
    message = event.get("last_assistant_message")
    if not isinstance(turn, str) or not IDENTIFIER.fullmatch(turn):
        return
    if not isinstance(message, str) or not message.startswith(MARKER):
        return
    text = message[len(MARKER):]
    if not safe_text(text):
        return
    target = dict(scope=scope, turn=fingerprint(scope, turn))
    check = client.request("reading", dict(op="check", **target))
    if is_digest(check.get("grant")):
        client.request("reading", dict(op="offer", grant=check["grant"], text=text, **target))


def hook():
    try:
        forward(sys.stdin.buffer)
    except Exception:
        pass  # Do not print payloads, request failures or traces into Codex.
    print("{}")


def current(owner):
    state = client.request("reading", dict(op="poll", owner=owner))
    if state.get("active") is not True:
        raise RuntimeError
    return state


def listen(scope, *, resident=False, stream=False):
    options = dict(op="open", scope=scope)
    if resident:
        options["resident"] = True
    if stream:
        options["stream"] = True
    reply = client.request("reading", options)
    owner = reply["owner"]
    try:
        mode = reply.get("mode") if stream else None
        if resident:
            if reply.get("resident") == "owned":
                print("正在预加载配音模型。退出时会释放本次独占的模型。")
            elif reply.get("resident") == "shared":
                print("复用工作室的模型或已有任务，退出不卸载共享模型。")
            else:
                print("工作室未提供预加载，按需合成。")
        else:
            print("按句使用配音模型，播完释放仅为朗读加载的模型。")
        if stream:
            if mode in {"mlx", "cuda"}:
                print("流式朗读已开启。" if mode == "mlx" else "尝试 CUDA 流式预览，实际声音可能与整句不同。")
            elif reply.get("reason") == "dictation":
                print("已启用听写核对，保留整句检查后播放。")
            else:
                print("当前工作室不支持逐块合成，改用整句检查后播放。")
        print("自动朗读中，按 Ctrl+C 立即停止。")
        fallback = None
        pending_load = reply.get("resident") == "owned"
        while True:
            state = current(owner)
            if pending_load and (state.get("loaded") or not state.get("warming")):
                print("配音模型已加载。" if state.get("loaded") else "预加载未完成，首句将按需重试。")
                pending_load = False
            key = state["job"]
            early = state.get("stream_id")
            if mode in {"mlx", "cuda"} and early and not fallback:
                cold = mode == "mlx" and state.get("cold") is True
                if not stream_turn(owner, early, cold=cold):
                    print("本句未提前出声，改用同一任务的整句检查结果。")
                    fallback = early
                    continue
                key = early
            elif key is not None:
                if fallback and key != fallback:
                    raise RuntimeError
                play_checked(owner, key, state["duration"])
            if key is not None:
                client.request("reading", dict(op="done", owner=owner, id=key))
                fallback = None
            time.sleep(0.1 if mode in {"mlx", "cuda"} else 0.35)
    finally:
        client.request("reading", dict(op="close", owner=owner))


def interrupt(*_):
    raise KeyboardInterrupt


def main():
    if sys.argv[1:] == ["event"]:
        hook()
        return
    parser = argparse.ArgumentParser(description="只在指定 Codex 会话自动朗读。")
    parser.add_argument("command", choices=["listen"])
    parser.add_argument("--resident", action="store_true", help="会话期间预加载并复用配音模型")
    parser.add_argument("--stream", action="store_true", help="允许在整句检查完成前播放")
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        sys.exit("请在可信项目的交互终端运行 listen。")
    signal.signal(signal.SIGTERM, interrupt)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, interrupt)
    try:
        print("仅授权当前目录", repr(os.getcwd()))
        scope = scope_for(getpass.getpass("输入要授权的 Codex 会话 ID（不回显） "))
        print(f"{TTL // 60} 分钟内，带「朗读：」的简短最终回复将通过随附预设外放。过滤可能漏掉隐私。")
        if args.resident:
            print("常驻将提前占用内存或显存。已有或共享模型由工作室继续管理。")
        if args.stream:
            print("流式可能先播放再发现质检或听写异常，已播内容无法撤回。提前播放不可用时尝试整句，无法打开输出时停止。")
        if input("仅在可信的非敏感会话中使用。确认请输入 YES ") == "YES":
            listen(scope, resident=args.resident, stream=args.stream)
    except KeyboardInterrupt:
        print("已停止朗读。")
    except Exception:
        sys.exit("朗读已停止。请检查授权时限、会话、随附预设、工作室版本和播放设备。")


if __name__ == "__main__":
    main()
