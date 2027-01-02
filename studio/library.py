"""Reference records stay separate from display and audition metadata. Drafts stay in memory."""
import base64
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass

from . import audio, auditions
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


def validate_name(value):
    name = value.strip() if isinstance(value, str) else ""
    if not name.isprintable() or not 1 <= len(name) <= 24:
        raise StudioError("请使用 1 到 24 个字符的音色名称。")
    return name


def validate_audition(value):
    if not isinstance(value, dict) or value.get("language") not in ("Chinese", "Japanese"):
        raise StudioError("请选择中文或日语试听。")
    scene = value.get("scene")
    if not isinstance(scene, str) or scene not in auditions.SCRIPTS["Chinese"]:
        raise StudioError("请选择试听场景。")
    return dict(language=value["language"], scene=scene, text=validate_text(value.get("text"), 300))


def require_consent(body):
    if body.get("consent") is not True:
        raise StudioError("请确认这是本人声音或已获得明确授权。")


class Library:
    def __init__(self, preset):
        self.root = private_dir(HOME / "voices")
        self.items = {}
        self.auditions = {}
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
            record = json.loads(path.read_text(encoding="utf-8"))
            name = record["name"]
            audition = auditions.initial(record["text"])
            # Keep the original record, including its name and library order, intact.
            alias = path.with_suffix(".name.json")
            if alias.is_file() and not alias.is_symlink():
                try:
                    saved = json.loads(alias.read_text(encoding="utf-8"))
                    # Older files held only a string. Keep name and audition in one atomic edit.
                    if isinstance(saved, dict):
                        name = validate_name(saved.get("name"))
                        audition = validate_audition(saved.get("audition"))
                    else:
                        name = validate_name(saved)
                except (OSError, ValueError, StudioError):
                    pass  # A damaged display label must not hide a working voice.
            self.items[path.stem] = name
            self.auditions[path.stem] = audition

    def listing(self):
        with self.lock:
            voices = []
            for key, name in self.items.items():
                item = dict(id=key, name=name, preset=key == "kimi")
                if key != "kimi":
                    item.update(audition=self.auditions[key].copy())
                voices.append(item)
            return voices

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
            return Profile(key, self.items[key], data["text"], base64.b64decode(data["pcm"]))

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
        name = validate_name(body.get("name"))
        with self.lock:
            draft = self._draft(key)
            if not draft.previewed or draft.previewed != validate_text(body["transcript"]):
                raise StudioError("请先用最新的录音文字完成合成试听。")
            self._check_unique(name)
            new_key = secrets.token_hex(16)
            record = dict(version=1, name=name, text=draft.previewed, consent_at=int(time.time()),
                          pcm=base64.b64encode(draft.pcm).decode("ascii"))
            save_json(self.root / (new_key + ".voice"), record)
            self.items[new_key] = name
            self.auditions[new_key] = auditions.initial(draft.previewed)
            del self.drafts[key]
            return {"id": new_key}

    def _check_unique(self, name, exclude=None):
        if any(k != exclude and label.casefold() == name.casefold() for k, label in self.items.items()):
            raise StudioError("这个名称已经用过了。")

    def rename(self, key, value, previous=None):
        result = self.edit(key, value, previous)
        return {"id": key, "name": result["name"]}

    def edit(self, key, value, previous=None, *, audition=None, previous_audition=None):
        name = validate_name(value)
        with self.lock:
            if not isinstance(key, str) or key == "kimi" or key not in self.items:
                raise StudioError("只能编辑已保存的自建音色。")
            if previous is not None and previous != self.items[key]:
                raise StudioError("音色名称已更新，请刷新页面后再编辑。")
            current = self.auditions[key]
            if previous_audition is not None and previous_audition != current:
                raise StudioError("试听设置已更新，请刷新页面后再编辑。")
            updated = current if audition is None else validate_audition(audition)
            if name != self.items[key] or updated != current:
                self._check_unique(name, exclude=key)
                path = self.root / (key + ".voice")
                if not path.is_file() or path.is_symlink():
                    raise StudioError("音色文件不存在，请刷新音色库。")
                save_json(path.with_suffix(".name.json"), dict(name=name, audition=updated))
                self.items[key] = name
                self.auditions[key] = updated
            return {"id": key, "name": name, "audition": updated.copy()}

    def remove(self, key):
        with self.lock:
            if key.startswith("draft-"):
                self.drafts.pop(key, None)
                return
            if key not in self.items or key == "kimi":
                raise StudioError("无法删除此音色。")
            (self.root / (key + ".voice")).unlink()
            del self.items[key]
            del self.auditions[key]
            (self.root / (key + ".name.json")).unlink(missing_ok=True)
