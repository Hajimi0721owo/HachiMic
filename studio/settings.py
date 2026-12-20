"""Local paths. Nothing in the checkout is mutable application state."""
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
    BASE = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "Voice Studio"
elif sys.platform != "darwin":
    BASE = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "voice-studio"
HOME = Path(os.environ.get("VOICE_HOME", BASE)).expanduser().resolve()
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


def private_dir(path):
    if path == ROOT or ROOT in path.parents:
        raise StudioError("请把 VOICE_HOME 设在源码目录之外。")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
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
