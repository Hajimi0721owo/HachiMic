"""Local CLI client. Never route private audio or control headers through a proxy."""
import base64
import hmac
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time

from .settings import (COMMAND, HOME, PORT, ROOT, WINDOWS, StudioError,
                       instance_proof, private_dir, runtime_path, validate_home)

CONFLICT = (f"无法确认端口 {PORT} 上的服务属于当前工作室。请核对 VOICE_HOME 和 VOICE_PORT。"
            "保留其他服务时，为新目录选择空闲端口。旧版请用原入口管理。")


class NotRunning(StudioError):
    pass


class Pending(StudioError):
    pass


def verify_instance(connection):
    # No path, control secret or user data in this probe. Bind proof to this TCP connection.
    try:
        key = (HOME / "control").read_bytes()
        if len(key) != 64 or len(bytes.fromhex(key.decode("ascii"))) != 32:
            raise StudioError(CONFLICT)
        nonce = secrets.token_hex(32)
        local_port = connection.sock.getsockname()[1]
        connection.request("GET", "/api/instance",
                           headers={"X-Voice-Studio": "1", "X-Voice-Challenge": nonce})
        reply = connection.getresponse()
        if reply.status != 200 or reply.will_close or reply.length != 64:
            raise StudioError(CONFLICT)
        expected = instance_proof(key, HOME, PORT, local_port, nonce)
        if not hmac.compare_digest(reply.read(), expected):
            raise StudioError(CONFLICT)
        return key.decode("ascii")
    except TimeoutError:
        raise Pending("端口暂未响应。若工作室还在启动，请稍后重试。") from None
    except (ValueError, OSError, HTTPException):
        raise StudioError(CONFLICT) from None


def request(route, data=None, binary=False):
    validate_home(HOME)
    # Direct loopback, no environment proxies, redirects or automatic reconnect after proof.
    # Do not let queued audio outlive an unresponsive foreground reader.
    chunk = route == "reading" and data and data.get("op") == "chunk"
    connection = HTTPConnection("127.0.0.1", PORT, timeout=1 if chunk else 4)
    connection.auto_open = False
    try:
        try:
            connection.connect()
        except TimeoutError:
            raise Pending("端口未响应，请等待启动或核对原端口，异常退出时见 docs/deployment.md。") from None
        except ConnectionRefusedError:
            raise NotRunning(f"工作室尚未启动，请先运行 {COMMAND} start。") from None
        control = verify_instance(connection)
        connection.sock.settimeout(1 if chunk else 90)
        headers = {"X-Voice-Studio": "1", "Content-Type": "application/json", "Connection": "close"}
        if route in {"reading", "shutdown", "listen", "reply"}:
            headers["X-Voice-Control"] = control
        body = json.dumps(data).encode() if data is not None else None
        connection.request("POST" if body else "GET", "/api/" + route, body=body, headers=headers)
        with connection.getresponse() as reply:
            if reply.status != 200:
                if reply.status >= 400 and reply.headers.get_content_type() == "application/json":
                    raise StudioError(json.load(reply)["error"])
                raise StudioError(f"服务请求失败 ({reply.status})。")
            if binary:
                return reply.read()
            result = json.load(reply)
            if route == "status" and (not isinstance(result, dict) or result.get("app") != "voice-studio"):
                raise StudioError(CONFLICT)
            return result
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        raise StudioError("工作室连接异常，已中止请求。请核对端口和服务状态。") from None
    finally:
        connection.close()


def start():
    try:
        return request("status")
    except NotRunning:
        if (HOME / "control").exists():
            raise StudioError("目录已有运行标记。若正在启动，请稍后重试。先核对原端口，"
                              "异常退出时按 docs/deployment.md 恢复，不要直接删除标记。")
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
            return request("status")
        except (NotRunning, Pending):
            continue
    raise StudioError(f"服务未能启动，请查看应用目录中的 studio.log 或运行 {COMMAND} serve。")


def stop():
    validate_home(HOME)
    control = HOME / "control"
    if not control.exists():
        try:
            request("status")
        except NotRunning:
            return {"stopped": True}
        raise StudioError(CONFLICT)
    request("shutdown", {})
    for _ in range(100):
        if not control.exists():
            return {"stopped": True}
        time.sleep(0.05)
    raise StudioError(f"服务正在退出，请稍后运行 {COMMAND} status。")


def render(payload, timeout=None, *, bundled=False):
    if timeout is None:
        timeout = 900 if WINDOWS else 300
    job = request("render-bundled" if bundled else "render", payload)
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


def check(info, voice, *, output=None, bundled=False):
    from .settings import GREETING
    import io
    import wave
    from array import array
    import math

    result = render(dict(text=GREETING, voice=voice, seed=13, temporary=True), bundled=bundled)
    sound = audio(result["id"])
    with wave.open(io.BytesIO(sound)) as reader:
        pcm = array("h", reader.readframes(reader.getnframes()))
        level = math.sqrt(sum(value ** 2 for value in pcm) / max(1, len(pcm))) / 32768
        if reader.getframerate() != 24000 or level < 0.005 or not 1 < result["duration"] < 20:
            raise StudioError("实测音量或时长异常，请重新检查模型。")
    report = dict(synthesis=True, seconds=result["duration"], first_ms=result["first_ms"],
                  playable_ms=result.get("playable_ms"), infer_ms=result["infer_ms"],
                  rms=round(level, 4), transcript=None, asr_check="not_tested",
                  speaker="未测试", microphone="未测试")
    if output:
        report["file"] = str(Path(write_new(output, sound)).resolve())
    if info["asr"]:
        try:
            report["transcript"] = transcribe(sound)["text"]
            if "欢迎" not in (report["transcript"] or ""):
                raise StudioError("听写未识别欢迎语。")
            report["asr_check"] = "passed"
        except (StudioError, OSError) as error:
            if not output:
                raise StudioError("合成完成，但听写未通过，请试听后核实。") from error
            report["asr_check"] = "failed"
            report["warning"] = "欢迎语已保存，但听写未通过。可先用文字配音。"
    return report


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
