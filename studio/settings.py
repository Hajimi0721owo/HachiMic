"""Local paths. Nothing in the checkout is mutable application state."""
import hmac
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
CATALOG = json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))
WINDOWS = sys.platform == "win32"
COMMAND = r".\voice.cmd" if WINDOWS else "./voice"
# Keep the original data directory so existing voices and history remain available.
BASE = Path.home() / "Library/Application Support/Voice Studio"
if WINDOWS:
    BASE = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local")) / "Voice Studio"
elif sys.platform != "darwin":
    BASE = Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local/share")) / "voice-studio"
_RAW_HOME = os.environ.get("VOICE_HOME", "").strip()
HOME = Path(_RAW_HOME if _RAW_HOME else BASE).expanduser().resolve()
CONFIG = HOME / "settings.json"
PORT = int(os.environ.get("VOICE_PORT", "8794"))
ADDRESS = f"127.0.0.1:{PORT}"
URL = "http://" + ADDRESS
RATE = 24000
GREETING = "你好，欢迎使用哈基麦！给你的 AI 一个声音。"
PHRASE = "今天的阳光刚刚好，窗外吹来一阵微风。我想泡一杯热茶，坐下来和你聊聊最近的趣事。"
LOCAL_PRESET = HOME / "preset.local.json"


class StudioError(Exception):
    """Safe to show to the caller."""


def instance_proof(key, home, port, peer_port, nonce):
    """Prove the server owns this data directory on this connection without sending either."""
    directory = os.path.normcase(str(home.resolve()))
    message = f"HachiMic/1 {port} {peer_port} {nonce} {directory}".encode()
    return hmac.digest(key, message, "sha256").hex().encode()


def validate_home(path=None):
    raw_path = Path(HOME if path is None else path).expanduser()
    target = raw_path.resolve()
    root = ROOT.resolve()
    if target == root or root in target.parents:
        raise StudioError("请把 VOICE_HOME 设在源码目录之外。")
    if WINDOWS:
        norm_target = os.path.normcase(str(target)).rstrip("\\/")
        norm_root = os.path.normcase(str(root)).rstrip("\\/")
        if norm_target == norm_root or norm_target.startswith(norm_root + os.sep):
            raise StudioError("请把 VOICE_HOME 设在源码目录之外。")
    root_exists = root.exists()
    for probe in (target, raw_path):
        for candidate in (probe, *probe.parents):
            try:
                exists = candidate.exists()
            except OSError:
                continue
            if not exists:
                continue
            if not candidate.is_dir():
                raise StudioError("VOICE_HOME 不能指向普通文件。")
            if root_exists and os.path.samefile(candidate, root):
                raise StudioError("请把 VOICE_HOME 设在源码目录之外。")
    return target


def private_dir(path):
    target = validate_home(path)
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def config():
    if CONFIG.is_file():
        try:
            data = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise StudioError("无法读取本地设置，已保留原文件。") from error
        if not isinstance(data, dict):
            raise StudioError("本地设置格式不正确，已保留原文件。")
        return data
    return {}


def runtime_path(profile=None):
    if not WINDOWS:
        return HOME / "runtime/bin/python"
    selected = profile or config().get("profile")
    if selected not in CATALOG["profiles"]:
        raise StudioError("请先双击 voice.cmd，选择配音方案并完成安装。")
    backend = CATALOG["profiles"][selected]["backend"]
    return HOME / "runtimes" / backend / "Scripts/python.exe"


def save_file(path, data):
    private_dir(path.parent)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temp:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
        # Windows cannot rename or unlink the file while this writer is open.
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def save_json(path, value):
    save_file(path, json.dumps(value, ensure_ascii=False, indent=2).encode())
