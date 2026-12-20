"""Local CLI client. Never route private audio or control headers through a proxy."""
import base64
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import (
    HTTPDefaultErrorHandler, HTTPErrorProcessor, HTTPHandler, HTTPRedirectHandler,
    OpenerDirector, Request, UnknownHandler,
)

from .settings import COMMAND, HOME, ROOT, URL, WINDOWS, StudioError, private_dir, runtime_path


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise StudioError("本地服务不应重定向，请核对端口。")


def local_opener():
    # URL is fixed to http://127.0.0.1. Install only HTTP and error handlers.
    # build_opener also initializes an unused TLS context at every poll on 3.12.
    opener = OpenerDirector()
    for handler in (UnknownHandler, HTTPHandler, HTTPDefaultErrorHandler, LocalOnly, HTTPErrorProcessor):
        opener.add_handler(handler())
    return opener


def request(route, data=None, binary=False):
    headers = {"X-Voice-Studio": "1", "Content-Type": "application/json"}
    if route in {"shutdown", "listen", "reply"}:
        headers["X-Voice-Control"] = (HOME / "control").read_text(encoding="ascii")
    body = json.dumps(data).encode() if data is not None else None
    req = Request(URL + "/api/" + route, data=body, headers=headers)
    try:
        with local_opener().open(req, timeout=90) as reply:
            if binary:
                return reply.read()
            return json.load(reply)
    except HTTPError as error:
        if error.headers.get_content_type() == "application/json":
            raise StudioError(json.load(error)["error"]) from None
        raise StudioError(f"服务请求失败 ({error.code})。") from None
    except URLError:
        raise StudioError(f"工作室尚未启动，请先运行 {COMMAND} start。") from None


def start():
    try:
        info = request("status")
    except StudioError:
        info = {}
    if info.get("app") == "voice-studio":
        if WINDOWS and not (HOME / "control").is_file():
            raise StudioError("端口已被另一个工作室使用，请选择其他 VOICE_PORT。")
        return info
    runtime = runtime_path()
    if not runtime.is_file():
        raise StudioError(f"请先执行 {COMMAND} plan 和 {COMMAND} install。")
    private_dir(HOME)
    log = HOME / "studio.log"
    if log.exists() and log.stat().st_size > 1_000_000:
        log.replace(HOME / "previous.log")
    options = {"start_new_session": True}
    if WINDOWS:
        options = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    with log.open("a", encoding="utf-8") as output:
        process = subprocess.Popen([str(runtime), "-I", "-Bu", "-X", "utf8",
                                    str(ROOT / "launcher.py"), "serve"],
                                   stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                                   cwd=HOME, **options)
    deadline = time.monotonic() + 120
    remind_at = time.monotonic() + 5
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        if time.monotonic() >= remind_at:
            print("HachiMic 仍在启动，首次准备运行环境可能需要一分钟…", file=sys.stderr)
            remind_at += 25
        time.sleep(0.2)
        try:
            info = request("status")
            if info.get("app") == "voice-studio":
                return info
        except StudioError:
            continue
    raise StudioError(f"服务未能启动，请查看应用目录中的 studio.log 或运行 {COMMAND} serve。")


def stop():
    control = HOME / "control"
    if control.exists():
        request("shutdown", {})
        for _ in range(100):
            if not control.exists():
                break
            time.sleep(0.05)
        else:
            raise StudioError(f"服务正在退出，请稍后运行 {COMMAND} status。")
    return {"stopped": True}


def render(payload, timeout=None):
    if timeout is None:
        timeout = 900 if WINDOWS else 300
    job = request("render", payload)
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            state = request("job", {"id": job["id"]})
            if state["state"] == "done":
                return state["result"]
            if state["state"] in {"failed", "cancelled"}:
                raise StudioError(state["error"] or "配音已停止。")
            time.sleep(0.16)
    except KeyboardInterrupt:
        request("cancel", {"id": job["id"]})
        raise
    request("cancel", {"id": job["id"]})
    raise StudioError("合成超时，任务已取消。")


def audio(key):
    return request("audio/" + key, binary=True)


def transcribe(data):
    return request("transcribe", {"wav": base64.b64encode(data).decode()})


def write_new(file, content):
    path = Path(file).expanduser()
    try:
        with path.open("xb") as out:
            out.write(content)
    except FileExistsError:
        raise StudioError("目标文件已存在，请换个文件名。") from None
    return str(path)


def check(info, voice):
    from .settings import GREETING
    import io
    import wave
    from array import array
    import math

    result = render(dict(text=GREETING, voice=voice, seed=13, temporary=True))
    sound = audio(result["id"])
    with wave.open(io.BytesIO(sound)) as reader:
        pcm = array("h", reader.readframes(reader.getnframes()))
        level = math.sqrt(sum(value ** 2 for value in pcm) / max(1, len(pcm))) / 32768
        if reader.getframerate() != 24000 or level < 0.005 or not 1 < result["duration"] < 20:
            raise StudioError("实测音量或时长异常，请重新检查模型。")
    heard = transcribe(sound)["text"] if info["asr"] else None
    if info["asr"] and (not heard or "欢迎" not in heard):
        raise StudioError("合成完成，但听写未通过，请试听后核实。")
    return dict(synthesis=True, seconds=result["duration"], first_ms=result["first_ms"],
                playable_ms=result.get("playable_ms"),
                infer_ms=result["infer_ms"], rms=round(level, 4), transcript=heard,
                speaker="未测试", microphone="未测试")


def bridge(args):
    payload = {"session": args.session}
    if args.command == "reply":
        message = dict(payload, turn=args.turn, text=args.text)
        sent = request("reply", message)
        if not args.listen:
            return sent
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        reply = request("listen", payload)["message"]
        if reply:
            return dict(payload, **reply)
        time.sleep(0.45)
    raise StudioError("等待超时。窗口仍在时可再次开始听。")
