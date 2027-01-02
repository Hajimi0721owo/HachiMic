"""Antigravity and Codex Stop hooks -> HachiMic local voice playback (non-blocking)."""
from __future__ import annotations

import array
import ctypes
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = {
    "enabled": True,
    "voice": "kimi",
    "speed": 1.0,
    "volume": 100,
    "max_chars": 85,
    "chinese_speech_mode": True,
    "meow_style": True,
    "meow_max": 2,
    "pronunciation_map": {},
    "voice_home": "",
    "port": 8794,
}


def find_checkout_root() -> Path | None:
    for env_key in ("HACHIMIC_REPO_DIR", "HACHIMIC_DIR"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            candidate = Path(raw).expanduser()
            if (candidate / "studio" / "__init__.py").is_file():
                return candidate.resolve()
    for candidate in (ROOT, *ROOT.parents):
        if (candidate / "studio" / "__init__.py").is_file():
            return candidate.resolve()
    return None


def default_voice_home() -> Path:
    override = os.environ.get("VOICE_HOME", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
        return (base / "HachiMic").resolve()
    if sys.platform == "darwin":
        return (Path.home() / "Library/Application Support/HachiMic").resolve()
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share"))
    return (base / "voice-studio").resolve()


def is_inside_directory(candidate: Path, parent: Path) -> bool:
    norm_c = Path(os.path.normcase(os.path.realpath(str(candidate))))
    norm_p = Path(os.path.normcase(os.path.realpath(str(parent))))
    return norm_c == norm_p or norm_c.is_relative_to(norm_p)


def resolve_voice_home(cfg: dict) -> Path | None:
    raw = cfg.get("voice_home")
    if isinstance(raw, str) and raw.strip():
        candidate = Path(raw.strip()).expanduser()
        if not candidate.is_absolute():
            anchor = find_checkout_root() or ROOT
            candidate = anchor / candidate
        candidate = candidate.resolve()
    else:
        candidate = default_voice_home()
    checkout = find_checkout_root()
    if checkout is not None and is_inside_directory(candidate, checkout):
        print(f"HachiMic hook refused voice_home inside checkout: {candidate}", file=sys.stderr)
        return None
    return candidate

DEFAULT_PRONUNCIATION_MAP = {
    "antigravity-gemini-pet": "粉金双子娘桌宠",
    "gemini-hachimic-bridge": "桌宠语音插件",
    "HachiMic": "哈基麦",
    "Antigravity": "反重力",
    "CrossPet": "跨宠",
    "Gemini 娘": "双子娘",
    "Gemini娘": "双子娘",
    "Gemini": "双子",
    "Codex": "代码助手",
    "Qwen3-TTS": "本地语音引擎",
    "Qwen": "千问",
    "DeepSeek": "深度求索",
    "Claude": "克劳德",
    "ChatGPT": "对话助手",
    "PowerShell": "终端",
    "GitHub": "代码仓库",
    "WebView2": "网页组件",
    "Windows 11": "系统",
    "Windows": "系统",
    "Node.js": "运行环境",
    "JavaScript": "脚本",
    "Python": "脚本语言",
    "JSON": "配置",
    "API": "接口",
    "URL": "链接",
    "CDP": "调试端口",
    "WebM": "透明动画",
    "WAV": "音频",
    "VRAM": "显存",
    "PID": "进程号",
    "CLI": "命令行",
    "TTS": "语音",
    "CORS": "跨域",
    "Hook": "钩子",
    "log": "日志",
    "bug": "小问题",
    "kimi": "哈基米",
    "OK": "好的",
}

_EXT_SPOKEN_MAP = {
    "json": "配置文件",
    "toml": "配置文件",
    "yaml": "配置文件",
    "yml": "配置文件",
    "ini": "配置文件",
    "cmd": "脚本",
    "bat": "脚本",
    "ps1": "脚本",
    "sh": "脚本",
    "command": "脚本",
    "py": "代码",
    "js": "代码",
    "mjs": "代码",
    "cjs": "代码",
    "ts": "代码",
    "tsx": "代码",
    "jsx": "代码",
    "wav": "音频",
    "mp3": "音频",
    "webm": "动画",
    "md": "文档",
    "txt": "文档",
    "log": "文档",
    "flag": "状态标记",
    "pid": "进程文件",
    "exe": "程序",
    "html": "页面",
    "css": "样式",
}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    cfg_path = ROOT / "agy_voice_config.json"
    if cfg_path.is_file():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    if not isinstance(cfg.get("voice_home"), str) or not cfg["voice_home"].strip():
        cfg["voice_home"] = ""
    return cfg


def log_line(voice_home: Path, msg: str) -> None:
    try:
        voice_home.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with (voice_home / "agy_hook.log").open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {msg}\n")
    except Exception:
        pass


def is_port_open(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except OSError:
        return False


TRAY_PORT = 18794


def read_local_api_token(voice_home: Path) -> str:
    try:
        token = (voice_home / "local_api.token").read_text(encoding="utf-8-sig").strip()
        return token if re.fullmatch(r"[a-zA-Z0-9]{32,128}", token) else ""
    except (OSError, UnicodeError):
        return ""


def wake_engine_via_tray(voice_home: Path, engine_port: int, timeout_s: float = 45.0) -> bool:
    token = read_local_api_token(voice_home)
    if not token or is_muted():
        return False
    host = f"127.0.0.1:{TRAY_PORT}"
    request = urllib.request.Request(f"http://{host}/v1/wake", data=b"{}", headers={
        "Host": host, "Origin": "https://crosspet.app",
        "Content-Type": "application/json",
    })
    # Never forward the local credential through a proxy or redirect.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPRedirectHandler())
    request.add_unredirected_header("X-HachiMic-Token", token)
    try:
        with opener.open(request, timeout=2.5) as response:
            state = json.load(response)
            if not state.get("ok") or state.get("muted") or not state.get("configValid", True):
                return False
    except (OSError, ValueError, AttributeError):
        return False
    status = urllib.request.Request(f"http://127.0.0.1:{engine_port}/api/status",
                                    headers={"X-Voice-Studio": "1"})
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if is_muted():
            return False
        if is_port_open(engine_port, 0.25):
            try:
                with opener.open(status, timeout=0.5) as response:
                    if response.status == 200:
                        return not is_muted()
            except OSError:
                pass
        time.sleep(min(0.5, max(0, deadline - time.monotonic())))
    return False


LANGUAGE_TAGS = {
    "zh": "Chinese", "zh-cn": "Chinese", "ja": "Japanese", "jp": "Japanese",
    "en": "English", "en-us": "English", "ko": "Korean", "de": "German",
    "fr": "French", "ru": "Russian", "pt": "Portuguese", "es": "Spanish", "it": "Italian",
}
LANGUAGE_TAGS.update({name.lower(): name for name in LANGUAGE_TAGS.values()})


def detect_speech_language(text: str) -> str:
    for pattern, language in ((r"[\u3040-\u309f\u30a0-\u30ff]", "Japanese"),
                              (r"[\u4e00-\u9fff]", "Chinese"),
                              (r"[\uac00-\ud7af]", "Korean"),
                              (r"[A-Za-z]", "English")):
        if re.search(pattern, text):
            return language
    return "Chinese"


def extract_voice_summary(content: str) -> tuple[str | None, str | None]:
    stripped = re.sub(r"```[\s\S]*?```", " ", content)
    matches = list(re.finditer(
        r"<!--\s*voice(?:\[\s*([A-Za-z_-]+)\s*\])?\s*:\s*([\s\S]*?)\s*-->",
        stripped, re.IGNORECASE,
    ))
    if not matches:
        return None, None
    tag, summary = matches[-1].groups()
    language = LANGUAGE_TAGS.get((tag or "").lower().replace("_", "-"))
    summary = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", summary)
    summary = re.sub(r"[ \t\r\f\v]+", " ", summary)
    summary = re.sub(r"\n(?: *\n)+", "\n", summary).strip()
    if not summary:
        return None, None
    if len(summary) > 220:
        ends = [m.end() for m in re.finditer(r"[。！？!?]|\.(?=\s|$)|\n", summary[:220])]
        summary = summary[:ends[-1] if ends else 220].rstrip()
    return summary, language or detect_speech_language(summary)


def normalize_for_chinese_tts(text: str, cfg: dict) -> str:
    """Normalize mixed Chinese/English technical text into smooth spoken Chinese."""
    if text and re.search(r"[\u3040-\u309f\u30a0-\u30ff]", text):
        return text
    if not text or not re.search(r"[\u4e00-\u9fff]", text):
        return text

    s = re.sub(r"[「」『』【】]", "", text)
    # Strip parenthetical notes that contain no Chinese (e.g. (antigravity-gemini-pet), (pid: 9008))
    for _ in range(3):
        updated = re.sub(r"[\(（][^\(\)（）\u4e00-\u9fff]*[\)）]", " ", s)
        if updated == s:
            break
        s = updated

    # Strip UUIDs, CLI flags, key=value pairs, and loopback IP:port
    s = re.sub(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b", " ", s)
    s = re.sub(r"(?<!\w)--[A-Za-z0-9-]+(?:=\S+)?", " ", s)
    s = re.sub(r"\b[A-Za-z_][A-Za-z0-9_]*=[^\s，。！？,.;:：]+", " ", s)
    s = re.sub(r"\b127\.0\.0\.1(?::\d+)?\b", "本地地址", s)
    s = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", " ", s)

    # Remove emojis / pictographs / symbols and normalize connectors
    s = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f\u200d]", " ", s)
    s = s.replace("开/关", "开关").replace("开 / 关", "开关")
    s = re.sub(r"[ \t\r\f\v]*[→➜➔↦]+[ \t\r\f\v]*", "，", s)
    s = re.sub(r"[ \t\r\f\v]*[—]{2,}[ \t\r\f\v]*|[ \t\r\f\v]*—[ \t\r\f\v]*", "，", s)
    s = re.sub(r"[ \t\r\f\v]*\|[ \t\r\f\v]*", "，", s)
    s = re.sub(r"[ \t\r\f\v]*·[ \t\r\f\v]*", " ", s)

    # Convert file paths / filenames with known extensions into natural Chinese nouns
    ext_pattern = "|".join(sorted(_EXT_SPOKEN_MAP.keys(), key=len, reverse=True))
    file_re = re.compile(
        rf"(?<![A-Za-z0-9_])(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.({ext_pattern})(?![A-Za-z0-9_])",
        re.IGNORECASE,
    )
    s = file_re.sub(lambda m: _EXT_SPOKEN_MAP.get(m.group(1).lower(), "文件"), s)

    # Apply merged pronunciation map BEFORE generic identifier stripping,
    # using '-' and '_' in boundary guards so sub-tokens inside 'agp-webm-active' aren't partially replaced.
    merged_map = dict(DEFAULT_PRONUNCIATION_MAP)
    user_map = cfg.get("pronunciation_map")
    if isinstance(user_map, dict):
        for k, v in user_map.items():
            if isinstance(k, str) and k.strip() and isinstance(v, str):
                merged_map[k.strip()] = v

    for term in sorted(merged_map.keys(), key=len, reverse=True):
        spoken_term = merged_map[term]
        if re.fullmatch(r"[A-Za-z0-9_ .-]+", term):
            pat = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(term)}(?![A-Za-z0-9_-])", re.IGNORECASE)
        else:
            pat = re.compile(re.escape(term))
        s = pat.sub(spoken_term, s)

    # Remove CSS selectors (#id), residual snake_case, kebab-case, dotted expressions, and camelCase/PascalCase identifiers
    s = re.sub(r"(?<!\w)#[A-Za-z][A-Za-z0-9_-]*\b", " ", s)
    s = re.sub(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+(?![A-Za-z0-9])", " ", s)
    s = re.sub(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+(?:\(\))?(?![A-Za-z0-9])", " ", s)
    s = re.sub(r"\b[a-z]+[A-Z][A-Za-z0-9]*\b", " ", s)
    s = re.sub(r"\b[A-Z][a-z]+[A-Z][A-Za-z0-9]*\b", " ", s)

    # Drop long or mixed alphanumeric unknown English tokens that cause TTS stuttering (keep short acronyms like AI)
    def _filter_en(match: re.Match[str]) -> str:
        tok = match.group(0)
        if tok.upper() in ("AI", "UI", "CPU", "GPU", "GIF"):
            return tok.upper()
        if any(ch.isdigit() for ch in tok) or len(tok) > 6:
            return " "
        return tok

    s = re.sub(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9]*(?![A-Za-z0-9])", _filter_en, s)

    # Replace remaining slashes between Chinese words
    s = re.sub(r"([\u4e00-\u9fff])[ \t\r\f\v]*/[ \t\r\f\v]*([\u4e00-\u9fff])", r"\1或\2", s)
    s = s.replace("/", " ")

    # Deduplicate repeated spoken file nouns (e.g., "配置文件配置文件" -> "配置文件")
    s = re.sub(r"(配置文件|配置|状态标记|进程文件|脚本|代码|音频|动画|文档|程序|页面|本地地址)(?:[ \t\r\f\v]*\1)+", r"\1", s)
    # Remove empty brackets and dangling prepositions/particles left after stripping code tokens
    s = re.sub(r"[\(（][ \t\r\f\v]*[\)）]", " ", s)
    s = s.replace("：", "，")
    s = re.sub(r"(?<=[\u4e00-\u9fff]):+|:+(?=[\u4e00-\u9fff])", "，", s)
    s = re.sub(r"[，,][ \t\r\f\v]*(?:日志)?(?:显示|为|是)[ \t\r\f\v]*(?=[，。！？!?]|$)", "", s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])[ \t\r\f\v]+(?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])[ \t\r\f\v]+(?=[，。！？；：、])", "", s)
    s = re.sub(r"(?<=[，。！？；：、])[ \t\r\f\v]+(?=[\u4e00-\u9fff])", "", s)

    # Clean repeated/leading punctuation per line
    cleaned_lines = []
    for line in s.splitlines():
        line = line.strip()
        line = re.sub(r"^[，,；;：:、。！？!?\s]+", "", line)
        line = re.sub(r"[，,；;、]+(?:\s*[，,；;、]+)+", "，", line)
        line = re.sub(r"[，,；;、]+\s*([。！？!?])", r"\1", line)
        line = re.sub(r"([。！？!?])\s*[，,；;、。！？!?]+", r"\1", line)
        line = line.strip()
        if line:
            cleaned_lines.append(line)
    return "\n".join(cleaned_lines)


def clean_markdown_for_speech(text: str, max_chars: int, cfg: dict | None = None) -> str:
    if not text:
        return ""
    # Remove fenced code blocks
    cleaned = re.sub(r"```[\s\S]*?```", " ", text)
    cleaned = re.sub(r"<!--[\s\S]*?-->", " ", cleaned)
    # Remove markdown tables (lines starting/ending with | or separator rows)
    lines = []
    for raw_line in cleaned.splitlines():
        s = raw_line.strip()
        if not s:
            lines.append("")
            continue
        if s.startswith("|") or re.fullmatch(r"[\|\s:\-]+", s):
            continue
        lines.append(s)
    cleaned = "\n".join(lines)
    # Convert markdown links [label](url) -> label
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    # Remove HTML tags
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    # Remove bare URLs and file:// links
    cleaned = re.sub(r"(?:https?|file)://\S+", " ", cleaned)
    # Remove Windows drive paths
    cleaned = re.sub(r"[A-Za-z]:\\[^\s\"'<>|]+", " ", cleaned)
    # Remove inline code backticks, keeping content
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    # Remove markdown headings, blockquotes, list markers, emphasis
    cleaned = re.sub(r"^\s{0,3}(?:#{1,6}|>+)\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = cleaned.replace("**", "").replace("__", "").replace("*", "").replace("~~", "")
    # Normalize mixed Chinese/English technical expressions before truncation
    if cfg is None or cfg.get("chinese_speech_mode", True):
        cleaned = normalize_for_chinese_tts(cleaned, cfg or {})
    # Collapse whitespace
    cleaned = re.sub(r"[ \t\r\f\v]+", " ", cleaned)
    cleaned = re.sub(r"\n{2,}", "\n", cleaned).strip()
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    # Truncate cleanly at a sentence boundary
    window = cleaned[:max_chars]
    best = -1
    for sep in ("。", "！", "？", "!", "?", "\n"):
        pos = window.rfind(sep)
        if pos > best:
            best = pos
    if best >= max_chars // 3:
        return window[: best + 1].strip()
    return window.rstrip(" ，,;；:：") + "。"


def apply_speech_style(text: str, cfg: dict) -> str:
    """Add subtle, natural '喵' endings only for spoken Chinese replies."""
    if not text or not cfg.get("meow_style", False):
        return text
    if not re.search(r"[\u4e00-\u9fff]", text) or "喵" in text:
        return text
    try:
        meow_max = max(0, int(cfg.get("meow_max", 2)))
    except Exception:
        meow_max = 2
    if meow_max <= 0:
        return text

    parts = re.split(r"([。！？!?\n]+)", text)
    segments: list[tuple[str, str]] = []
    for i in range(0, len(parts), 2):
        body = parts[i]
        sep = parts[i + 1] if i + 1 < len(parts) else ""
        if body or sep:
            segments.append((body, sep))

    candidates: list[int] = []
    for idx, (body, _sep) in enumerate(segments):
        stripped = body.rstrip()
        if not stripped:
            continue
        last_ch = stripped[-1]
        if "\u4e00" <= last_ch <= "\u9fff" and last_ch not in ("喵", "吗", "嘛", "么"):
            candidates.append(idx)

    if not candidates:
        return text

    if len(candidates) >= 3 and len(text) >= 65 and meow_max >= 2:
        chosen = {candidates[0], candidates[-1]}
    else:
        chosen = {candidates[-1]}

    rebuilt: list[str] = []
    for idx, (body, sep) in enumerate(segments):
        if idx in chosen:
            trimmed = body.rstrip()
            tail_ws = body[len(trimmed):]
            if sep:
                rebuilt.append(trimmed + "喵" + tail_ws + sep)
            else:
                rebuilt.append(trimmed + "喵。" + tail_ws)
        else:
            rebuilt.append(body + sep)
    return "".join(rebuilt)


def find_latest_model_reply(transcript_path: Path) -> tuple[int | None, str]:
    if not transcript_path.is_file():
        return None, ""
    raw_lines = transcript_path.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in reversed(raw_lines):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if (
            obj.get("source") == "MODEL"
            and obj.get("type") == "PLANNER_RESPONSE"
            and obj.get("status") == "DONE"
            and not obj.get("tool_calls")
            and isinstance(obj.get("content"), str)
            and obj.get("content").strip()
        ):
            step_idx = obj.get("step_index")
            return (int(step_idx) if isinstance(step_idx, int) else None), obj["content"]
    return None, ""


def load_state(state_path: Path) -> dict:
    if state_path.is_file():
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_state(state_path: Path, state: dict) -> None:
    try:
        # Keep only the latest 100 conversations to avoid unbounded growth
        if len(state) > 100:
            keys = list(state.keys())[-100:]
            state = {k: state[k] for k in keys}
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _is_same_worker_handle(handle, expected_script: str, expected_flag: str) -> bool:
    kernel32 = ctypes.windll.kernel32
    ntdll = ctypes.windll.ntdll
    kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint32)
    ]
    kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int
    size = ctypes.c_uint32(1024)
    image_buf = ctypes.create_unicode_buffer(size.value)
    if not kernel32.QueryFullProcessImageNameW(handle, 0, image_buf, ctypes.byref(size)):
        return False
    image_name = os.path.basename(image_buf.value).lower()
    if image_name not in ("python.exe", "pythonw.exe"):
        return False

    ntdll.NtQueryInformationProcess.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)
    ]
    ntdll.NtQueryInformationProcess.restype = ctypes.c_long
    required = ctypes.c_uint32(0)
    ntdll.NtQueryInformationProcess(handle, 60, None, 0, ctypes.byref(required))
    ptr_size = ctypes.sizeof(ctypes.c_void_p)
    if required.value < 2 * ptr_size or required.value > 131072:
        return False
    buf = ctypes.create_string_buffer(required.value)
    used = ctypes.c_uint32(0)
    if ntdll.NtQueryInformationProcess(handle, 60, buf, required.value, ctypes.byref(used)) != 0:
        return False
    length = ctypes.c_uint16.from_buffer(buf, 0).value
    data_ptr = ctypes.c_size_t.from_buffer(buf, ptr_size).value
    base_addr = ctypes.addressof(buf)
    offset = data_ptr - base_addr
    if offset < 2 * ptr_size or offset > required.value - length or length % 2 != 0:
        return False
    cmdline = ctypes.string_at(base_addr + offset, length).decode("utf-16le", errors="ignore")
    norm_cmd = cmdline.replace("/", "\\").lower()
    norm_script = expected_script.replace("/", "\\").lower()
    return norm_script in norm_cmd and expected_flag.lower() in norm_cmd


def stop_previous_speaker(pid_file: Path) -> None:
    if not pid_file.is_file():
        return
    try:
        old_pid = int(pid_file.read_text(encoding="ascii").strip())
    except Exception:
        return
    if old_pid <= 0 or old_pid == os.getpid():
        return
    expected_script = str(Path(__file__).resolve())
    expected_flag = "--preview" if pid_file.name == "agy_preview.pid" else "--speak-file"
    try:
        if sys.platform == "win32":
            PROCESS_TERMINATE = 0x0001
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
            kernel32.OpenProcess.restype = ctypes.c_void_p
            kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            kernel32.TerminateProcess.restype = ctypes.c_int
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_int
            handle = kernel32.OpenProcess(PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION, False, old_pid)
            if not handle:
                return
            try:
                if not _is_same_worker_handle(handle, expected_script, expected_flag):
                    pid_file.unlink(missing_ok=True)
                    return
                kernel32.TerminateProcess(handle, 0)
            finally:
                kernel32.CloseHandle(handle)
        else:
            cmdline_path = Path(f"/proc/{old_pid}/cmdline")
            if not cmdline_path.is_file():
                return
            cmdline = cmdline_path.read_bytes().decode("utf-8", errors="ignore").replace("\x00", " ")
            if expected_script not in cmdline or expected_flag not in cmdline:
                pid_file.unlink(missing_ok=True)
                return
            os.kill(old_pid, 15)
    except Exception:
        pass


def is_muted() -> bool:
    return (ROOT / "voice_muted.flag").is_file()


def parse_volume(value) -> int:
    if type(value) not in (int, float) or not 0 <= value <= 100:
        return 100
    return int(value)


def parse_speed(value) -> float:
    if type(value) not in (int, float) or not 0.70 <= value <= 1.50:
        return 1.0
    return round(float(value), 2)


def scale_wav_volume(wav_bytes: bytes, volume: int) -> bytes:
    if volume >= 100:
        return wav_bytes
    if volume <= 0:
        return b""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as src:
            if (src.getcomptype(), src.getnchannels(), src.getsampwidth(), src.getframerate()) != ("NONE", 1, 2, 24000):
                raise ValueError("expected mono 24 kHz PCM16")
            frames = src.getnframes()
            pcm = src.readframes(frames + 1)
            if len(pcm) != frames * 2:
                raise ValueError("invalid PCM length")
    except (wave.Error, EOFError) as exc:
        raise ValueError("invalid WAV") from exc
    if not pcm:
        return b""
    samples = array.array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    gain = (volume / 100.0) ** 2
    for i, sample in enumerate(samples):
        samples[i] = max(-32768, min(32767, round(sample * gain)))
    if sys.byteorder != "little":
        samples.byteswap()
    output = io.BytesIO()
    with wave.open(output, "wb") as dst:
        dst.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        dst.writeframes(samples.tobytes())
    return output.getvalue()


@contextmanager
def playback_mutex(timeout_ms: int):
    if sys.platform != "win32":
        yield True
        return
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    kernel.ReleaseMutex.argtypes = kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateMutexW(None, False, r"Local\HachiMic_VoicePlayback")
    if not handle:
        raise ctypes.WinError()
    try:
        result = kernel.WaitForSingleObject(handle, timeout_ms)
        if result == 0xFFFFFFFF:
            raise ctypes.WinError()
        acquired = result in (0, 0x80)  # WAIT_OBJECT_0 or WAIT_ABANDONED
        try:
            yield acquired
        finally:
            if acquired:
                kernel.ReleaseMutex(handle)
    finally:
        kernel.CloseHandle(handle)


def scene_for(agent, sentence):
    # Only spoken Japanese, never an estimate of account usage.
    s = re.sub(r"「[^」]*」|『[^』]*』|“[^”]*”", "", sentence).strip()
    if re.search(r"もし|たとえば|例えば|場合|という例|かもしれ|でしょうか|ですか[？?]?$", s):
        return None
    if agent == "gpt":
        if (re.search(r"(?:上限|利用枠|制限|クォータ|回数枠|残り回数).{0,14}(?:リセット|回復|解除|復活|更新)(?:され|し)た|(?:上限|利用枠|制限|クォータ|回数枠|残り回数).{0,14}(?:リセット|回復|解除|復活|更新)(?:され|し)ました", s)
                and not re.search(r"[?？]|たら|た場合|ない|ません|なら|とき|時は", s)):
            return "refresh"
        if re.search(r"正気なの[！!？?]|今.{0,8}(?:やった|終わった)ばっかり|終わったところなのに|また残業[！!？?]|もう勘弁して[！!]|えっ[、, ]*また[！!？?]", s):
            return "protest"
    if agent == "gemini" and not re.search(r"[?？]|じゃない|ではない|ありません|なら|たら|ないです|設定", s):
        if re.search(r"(?:上限|利用枠|クォータ).{0,6}(?:ギリギリ|ぎりぎり|間近)|もうすぐ.{0,6}上限(?:です|だ|に達し)|(?:利用枠|残り回数|クォータ).{0,7}(?:わずか|僅か|あと少し)", s):
            return "low"
    if re.search(r"もうへとへと|もうヘトヘト|もうくたくた|もう限界だよ|もう眠い|まだ帰れない|何倍も上げたのに|また徹夜か|もうこんな時間", s):
        return "tired"
    return None


def scene_parts(agent, text):
    parts = []
    mood = "daily"
    for chunk in re.split(r"(?<=[。！？!?\n])(?![。！？!?])", text):
        if not chunk:
            continue
        cue = scene_for(agent, chunk)
        if cue and cue != mood and parts and len(parts) < 3 and len(parts[-1][1].strip()) >= 6:
            parts.append([cue, chunk])
        elif parts:
            parts[-1][1] += chunk
            if cue and len(parts) < 3:
                parts[-1][0] = cue
        else:
            parts.append([cue or mood, chunk])
        mood = parts[-1][0]
    return parts


def routed_config(cfg, agent, lang, mood="daily"):
    if lang != "Japanese":
        return cfg if agent == "gemini" else None
    home = resolve_voice_home(cfg)
    if home is None:
        return None
    try:
        entry = json.loads((home / "voice_by_language.json").read_text(encoding="utf-8-sig"))[agent]
        for voice in (entry.get("scenes", {}).get(mood), entry[lang]):
            if not isinstance(voice, str) or not re.fullmatch(r"[a-f0-9]{32}", voice):
                continue
            prefix = str(entry.get("name_prefix", "") or "")
            try:
                record = json.loads((home / "voices" / (voice + ".voice")).read_text(encoding="utf8"))
                if isinstance(record, dict) and (not prefix or str(record.get("name", "")).startswith(prefix)):
                    return dict(cfg, voice=voice)
            except (OSError, ValueError):
                pass
            log_line(home, f"ignored mismatched or missing Japanese voice: {agent} {mood}")
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        pass
    log_line(home, f"skipped: missing Japanese voice for {agent}")
    return None


def run_worker(speak_file: Path) -> int:
    cfg = load_config()
    voice_home = resolve_voice_home(cfg)
    if voice_home is None:
        try:
            speak_file.unlink(missing_ok=True)
        except Exception:
            pass
        return 0
    volume = parse_volume(cfg.get("volume", 100))
    try:
        if volume <= 0:
            log_line(voice_home, "worker skipped: volume=0")
            return 0
        raw_text = speak_file.read_text(encoding="utf-8").strip()
    except Exception as exc:
        log_line(voice_home, f"worker read error: {type(exc).__name__}")
        return 1
    finally:
        try:
            speak_file.unlink(missing_ok=True)
        except Exception:
            pass

    text = raw_text
    lang = None
    agent = "gemini"
    if raw_text.startswith("{"):
        try:
            message = json.loads(raw_text)
        except json.JSONDecodeError:
            message = None
        if isinstance(message, dict) and isinstance(message.get("text"), str):
            text = message["text"].strip()
            lang = message.get("language")
            agent = message.get("agent", "gemini")
    if not text:
        return 0
    if not isinstance(lang, str) or not lang.strip():
        lang = detect_speech_language(text)
    if lang == "Japanese":
        parts = scene_parts(agent, text)
        plan = []
        for mood, line in parts:
            selected = routed_config(cfg, agent, lang, mood)
            if not selected:
                return 0
            if agent == "gemini" and mood == "low" and re.fullmatch(
                r"(?:もう)?上限(?:ギリギリ|ぎりぎり)(?:です|だよ|なのに)?[。！!…]*", line.strip()
            ):
                line = "もう上限ギリギリなのに……ご主人様……"
            plan.append((selected["voice"], line))
        cfg = dict(cfg, voice=plan[0][0], scene_plan=plan)
    else:
        cfg = routed_config(cfg, agent, lang)
    if not cfg or not cfg.get("enabled", True):
        return 0
    return play_speech(cfg, text, volume, preview=False, language=lang)


def run_preview() -> int:
    cfg = load_config()
    home = resolve_voice_home(cfg)
    if home is None:
        return 0
    volume = parse_volume(cfg.get("volume", 100))
    if is_muted():
        log_line(home, "preview skipped: muted")
        return 0
    if volume <= 0:
        log_line(home, "preview skipped: volume=0")
        return 0
    text = "你好，这是当前音量和语速的试听效果，听起来舒服吗？"
    text = clean_markdown_for_speech(text, int(cfg.get("max_chars", 85)), cfg)
    return play_speech(cfg, apply_speech_style(text, cfg), volume, preview=True, language=detect_speech_language(text))


def split_speech_lines(text: str, max_line: int | None = None, language: str = "Chinese") -> str:
    english = language == "English"
    if max_line is None:
        max_line = 110 if english else 48
    if max_line < 1:
        raise ValueError("max_line must be positive")
    margin = 16 if english else 8
    lines = []
    for sentence in re.split(r"\n|(?<=[。！？!?])(?![。！？!?])|(?<=\.)(?=\s+[A-Z])", text):
        sentence = sentence.strip()
        while len(sentence) > max_line:
            window = sentence[:max_line]
            limit = min(max_line, len(sentence) - margin)
            cuts = [m.end() for m in re.finditer(r"[，；,;、]", window)
                    if margin <= m.end() <= limit]
            if english and not cuts:
                cuts = [m.start() for m in re.finditer(r"\s+", window)
                        if margin <= m.start() <= limit]
            cut = cuts[-1] if cuts else min(max_line, max(margin, limit))
            lines.append(sentence[:cut].rstrip())
            sentence = sentence[cut:].lstrip()
        if sentence:
            lines.append(sentence)
    return "\n".join(lines)


def max_expected_duration(text: str, speed: float) -> float:
    n = max(1, len(re.sub(r"[\s，。！？；：、,.!?;:\-—]+", "", text)))
    segs = max(1, sum(1 for ln in text.splitlines() if ln.strip()))
    return max(8.5, n * 0.36 + segs * 0.8 + 3.0) / max(0.7, speed)


def wav_duration_seconds(wav_bytes: bytes, fallback=None) -> float:
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            return wav.getnframes() / float(wav.getframerate())
    except (wave.Error, ZeroDivisionError, EOFError):
        return float(fallback or 0.0)


def join_scene_audio(clips):
    if len(clips) == 1:
        return clips[0]
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        for index, clip in enumerate(clips):
            with wave.open(io.BytesIO(clip), "rb") as reader:
                fmt = reader.getparams()[:3]
                if not index:
                    expected = fmt
                    writer.setparams(reader.getparams())
                elif fmt != expected:
                    raise ValueError("scene audio format mismatch")
                else:
                    writer.writeframes(bytes(int(fmt[2] * 0.16) * fmt[0] * fmt[1]))
                writer.writeframes(reader.readframes(reader.getnframes()))
    return out.getvalue()


def play_speech(cfg: dict, text: str, volume: int, preview: bool, language: str = "Chinese") -> int:
    home = resolve_voice_home(cfg)
    if home is None:
        return 0
    role = "preview" if preview else "worker"
    pid_file = home / ("agy_preview.pid" if preview else "agy_speaker.pid")
    try:
        home.mkdir(parents=True, exist_ok=True)
        if not preview:
            stop_previous_speaker(pid_file)
            pid_file.write_text(str(os.getpid()), encoding="ascii")
        with playback_mutex(100 if preview else 15000) as acquired:
            if not acquired:
                log_line(home, f"{role} skipped: busy")
                return 0
            if preview:
                pid_file.write_text(str(os.getpid()), encoding="ascii")
            port = int(cfg.get("port", 8794))
            if is_muted():
                log_line(home, f"{role} skipped: muted")
                return 0
            if not is_port_open(port):
                if not is_port_open(TRAY_PORT) or not wake_engine_via_tray(home, port):
                    log_line(home, f"{role} skipped: wake failed or muted")
                    return 0
            os.environ["VOICE_HOME"] = str(home)
            os.environ["VOICE_PORT"] = str(port)
            checkout_root = find_checkout_root()
            if checkout_root is None:
                log_line(home, f"{role} skipped: HachiMic checkout root not found")
                return 0
            if str(checkout_root) not in sys.path:
                sys.path.insert(0, str(checkout_root))
            from studio import client, renders

            supported = getattr(renders, "SUPPORTED_LANGUAGES", None)
            has_lang = isinstance(supported, dict)
            if language != "Chinese" and (not has_lang or language.strip().lower() not in supported):
                log_line(home, f"{role} skipped: backend does not support language={language}")
                return 0

            clips = []
            for voice, line in cfg.get("scene_plan", [(str(cfg.get("voice", "kimi")), text)]):
                # Short Japanese reactions and their follow-ups share one generation.
                if language == "Japanese" and len(line) <= 90:
                    spoken_text = re.sub(r"[\r\n]+", " ", line).strip()
                else:
                    spoken_text = split_speech_lines(line, language=language)
                payload = {
                    "voice": voice,
                    "text": spoken_text,
                    "speed": parse_speed(cfg.get("speed", 1.0)),
                    "temporary": True,
                }
                if has_lang:
                    payload["language"] = language
                for attempt in range(2):
                    if language == "Japanese":
                        # Optional per-voice seed overrides from local config.
                        scene_seeds = cfg.get("scene_seeds") if isinstance(cfg.get("scene_seeds"), dict) else {}
                        seed = int(scene_seeds.get(voice, 13))
                        payload["seed"] = seed + attempt
                    if is_muted():
                        log_line(home, f"{role} skipped: muted")
                        return 0
                    res = client.render(payload)
                    raw_wav = client.audio(res["id"])
                    duration = wav_duration_seconds(raw_wav, res.get("duration"))
                    limit = max_expected_duration(spoken_text, payload["speed"])
                    if duration <= limit:
                        break
                    if attempt == 0:
                        log_line(home, f"{role} abnormal duration={duration:.2f}s > {limit:.2f}s, retrying")
                        continue
                    log_line(home, f"{role} skipped: abnormal duration after retry ({duration:.2f}s > {limit:.2f}s)")
                    return 0
                wav_bytes = scale_wav_volume(raw_wav, volume)
                if not wav_bytes:
                    log_line(home, f"{role} skipped: empty audio")
                    return 0
                clips.append((wav_bytes, f"{role} spoke voice={voice} lang={language} chars={len(line)} duration={duration:.2f}s infer_ms={res.get('infer_ms')}"))
            if sys.platform == "win32":
                import winsound
                joined = join_scene_audio([clip for clip, _ in clips])
                if is_muted():
                    log_line(home, f"{role} skipped: muted")
                    return 0
                winsound.PlaySound(joined, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            for _, record in clips:
                log_line(home, record)
    except Exception as exc:
        log_line(home, f"{role} skipped: {type(exc).__name__}: {exc}")
    finally:
        try:
            if pid_file.read_text(encoding="ascii").strip() == str(os.getpid()):
                pid_file.unlink(missing_ok=True)
        except OSError:
            pass
    return 0


def resolve_background_python() -> str:
    """Prefer GUI-subsystem pythonw.exe on Windows to prevent console window flashes."""
    if sys.platform == "win32":
        candidates = []
        base_exe = getattr(sys, "_base_executable", None)
        if base_exe:
            candidates.append(Path(base_exe).with_name("pythonw.exe"))
        candidates.append(Path(sys.executable).with_name("pythonw.exe"))
        for cand in candidates:
            if cand.is_file():
                return str(cand)
    return sys.executable


def run_hook(force: bool = False, agent: str = "gemini") -> None:
    cfg = load_config()
    voice_home = resolve_voice_home(cfg)
    if voice_home is None:
        return
    try:
        raw = sys.stdin.buffer.read(512 * 1024)
        event = json.loads(raw.decode("utf-8-sig")) if raw else {}
    except Exception as exc:
        log_line(voice_home, f"hook stdin parse error: {type(exc).__name__}")
        return

    if not isinstance(event, dict):
        return
    if not cfg.get("enabled", True):
        return
    if is_muted():
        log_line(voice_home, "skipped: muted")
        return

    if parse_volume(cfg.get("volume", 100)) <= 0:
        log_line(voice_home, "skipped: volume=0")
        return

    if agent == "gpt":
        if event.get("hook_event_name") != "Stop":
            return
        content = event.get("last_assistant_message")
        if not isinstance(content, str) or not content.strip():
            return
        conv_id = str(event.get("session_id") or "unknown")
        step_idx = event.get("turn_id")
        state_path = voice_home / "codex_ja_state.json"
    else:
        if event.get("terminationReason") not in ("NO_TOOL_CALL", "TERMINAL_STEP_TYPE"):
            return
        transcript_raw = event.get("transcriptPath")
        if not transcript_raw:
            return
        step_idx, content = find_latest_model_reply(Path(transcript_raw))
        if not content:
            return
        conv_id = str(event.get("conversationId") or "unknown")
        state_path = voice_home / "agy_hook_state.json"

    state = load_state(state_path)
    if not force and step_idx is not None and state.get(conv_id) == step_idx:
        log_line(voice_home, f"skipped: duplicate conv={conv_id} step={step_idx}")
        return

    summary, lang = extract_voice_summary(content)
    source = "summary" if summary else "fallback"
    if summary:
        spoken = summary
        if lang == "Chinese":
            if not cfg.get("meow_style", False):
                spoken = re.sub(r"喵+(?=[。！？!?~～\s]|$)", "", summary)
            elif "喵" not in summary:
                spoken = apply_speech_style(summary, cfg)
    else:
        limit = int(cfg.get("max_chars", 85))
        cleaned = clean_markdown_for_speech(content, limit, dict(cfg, chinese_speech_mode=False))
        lang = detect_speech_language(cleaned)
        if lang == "Japanese":
            first = re.split(r"[。！？!?\n]", cleaned, maxsplit=1)[0]
            if re.search(r"[\u4e00-\u9fff]", first) and not re.search(r"[\u3040-\u30ff]", first):
                lang = "Chinese"
        if lang != "Japanese":
            cleaned = clean_markdown_for_speech(content, limit, cfg)
            lang = detect_speech_language(cleaned) if lang != "Chinese" else lang
        spoken = apply_speech_style(cleaned, cfg) if lang == "Chinese" else cleaned
    if agent == "gpt" and lang != "Japanese":
        return
    port = int(cfg.get("port", 8794))
    if not is_port_open(port, timeout=0.25) and not is_port_open(TRAY_PORT):
        log_line(voice_home, "skipped: engine and tray offline")
        return
    if not spoken:
        log_line(voice_home, "skipped: empty after clean")
        return

    voice_home.mkdir(parents=True, exist_ok=True)
    if step_idx is not None:
        state[conv_id] = step_idx
        save_state(state_path, state)

    fd, tmp_name = tempfile.mkstemp(prefix="agy_speak_", suffix=".txt", dir=str(voice_home))
    os.close(fd)
    tmp_path = Path(tmp_name)
    tmp_path.write_text(json.dumps({"text": spoken, "language": lang, "agent": agent}, ensure_ascii=False), encoding="utf-8")

    creationflags = 0
    startupinfo = None
    if sys.platform == "win32":
        creationflags = (
            subprocess.CREATE_NO_WINDOW
            | subprocess.CREATE_NEW_PROCESS_GROUP
        )
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE

    subprocess.Popen(
        [resolve_background_python(), "-I", "-B", str(Path(__file__).resolve()), "--speak-file", str(tmp_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=str(ROOT),
        creationflags=creationflags,
        startupinfo=startupinfo,
        close_fds=True,
    )
    log_line(voice_home, f"dispatched agent={agent} source={source} lang={lang} conv={conv_id} step={step_idx} chars={len(spoken)}")


def main() -> int:
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] == "--speak-file":
        return run_worker(Path(args[1]))
    if args == ["--preview"]:
        return run_preview()
    force = "--force" in args
    try:
        run_hook(force=force, agent="gpt" if "--codex-ja" in args else "gemini")
    except Exception as exc:
        try:
            cfg = load_config()
            home = resolve_voice_home(cfg)
            if home is not None:
                log_line(home, f"hook unhandled: {type(exc).__name__}")
        except Exception:
            pass
    print("{}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
