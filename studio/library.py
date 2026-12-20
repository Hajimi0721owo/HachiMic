"""Saved voices live in single private files. Preview drafts never touch disk."""
import base64
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass

from . import audio
from .settings import HOME, StudioError, private_dir, save_json


@dataclass
class Profile:
    key: str
    name: str
    text: str
    pcm: bytes
    temporary: bool = False


@dataclass
class Draft:
    pcm: bytes
    expires: float
    previewed: str = ""


def validate_text(value, limit=200):
    if not isinstance(value, str) or not re.search(r"[^\W_]", value) or len(value) > limit:
        raise StudioError(f"请输入 1 至 {limit} 个字符的朗读内容。")
    if "<|" in value or any(ord(c) < 32 and c not in "\t\r\n" for c in value):
        raise StudioError("请去掉特殊控制字符。")
    return value.strip()


def require_consent(body):
    if body.get("consent") is not True:
        raise StudioError("请确认这是本人声音或已获得明确授权。")


class Library:
    def __init__(self, preset):
        self.root = private_dir(HOME / "voices")
        self.items = {}
        self.drafts = {}
        self.lock = threading.RLock()
        self.builtin = None
        if preset:
            name, text, raw = preset
            try:
                self.builtin = Profile("kimi", name, validate_text(text), audio.decode_wav(raw, limit=20))
            except StudioError:
                # An invalid optional binding must not block access to saved voices.
                pass
            else:
                self.items["kimi"] = name
        for path in sorted(self.root.glob("*.voice"), key=lambda file: file.stat().st_mtime):
            if path.is_symlink() or not re.fullmatch("[a-f0-9]{32}", path.stem):
                continue
            self.items[path.stem] = json.loads(path.read_text(encoding="utf-8"))["name"]

    def listing(self):
        with self.lock:
            return [dict(id=key, name=name, preset=key == "kimi")
                    for key, name in self.items.items()]

    def get(self, key, transcript=None):
        with self.lock:
            if key in self.drafts:
                draft = self._draft(key)
                return Profile(key, "试听", validate_text(transcript), draft.pcm, temporary=True)
            if key not in self.items:
                raise StudioError("音色不存在或试音已过期，请重新选择。")
            if key == "kimi":
                return self.builtin
            file = self.root / (key + ".voice")
            data = json.loads(file.read_text(encoding="utf-8"))
            return Profile(key, data["name"], data["text"], base64.b64decode(data["pcm"]))

    def _draft(self, key):
        draft = self.drafts.get(key)
        if not draft or time.monotonic() >= draft.expires:
            raise StudioError("临时录音已过期，请重新录制。")
        return draft

    def expire(self):
        with self.lock:
            expired = {key for key, draft in self.drafts.items() if time.monotonic() >= draft.expires}
            for key in expired:
                del self.drafts[key]
            return expired

    def add(self, pcm):
        with self.lock:
            if len(self.drafts) >= 5:
                raise StudioError("临时录音过多，请稍后再试。")
            key = "draft-" + secrets.token_hex(16)
            self.drafts[key] = Draft(audio.prepare_reference(pcm), time.monotonic() + 300)
            return key

    def previewed(self, profile):
        with self.lock:
            self._draft(profile.key).previewed = profile.text

    def save(self, body):
        require_consent(body)
        key = body["id"]
        name = body["name"].strip()
        if not name.isprintable() or not 1 <= len(name) <= 24:
            raise StudioError("请使用 1 到 24 个字符的音色名称。")
        with self.lock:
            draft = self._draft(key)
            if not draft.previewed or draft.previewed != validate_text(body["transcript"]):
                raise StudioError("请先用最新的录音文字完成合成试听。")
            if name.casefold() in {item.casefold() for item in self.items.values()}:
                raise StudioError("这个名称已经用过了。")
            new_key = secrets.token_hex(16)
            record = dict(version=1, name=name, text=draft.previewed, consent_at=int(time.time()),
                          pcm=base64.b64encode(draft.pcm).decode("ascii"))
            save_json(self.root / (new_key + ".voice"), record)
            self.items[new_key] = name
            del self.drafts[key]
            return {"id": new_key}

    def remove(self, key):
        with self.lock:
            if key.startswith("draft-"):
                self.drafts.pop(key, None)
                return
            if key not in self.items or key == "kimi":
                raise StudioError("无法删除此音色。")
            (self.root / (key + ".voice")).unlink()
            del self.items[key]
