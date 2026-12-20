"""A take is immutable. Build all derived timings from the actual selected WAVs."""
import io
import json
import re
import threading
import zipfile

from . import audio
from .settings import HOME, RATE, StudioError, private_dir, save_file, save_json


def check_id(key):
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
        raise StudioError("无效的片段编号。")
    return key


def timestamp(ms):
    minutes, seconds = divmod(ms // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms % 1000:03}"


class Archive:
    def __init__(self):
        self.root = private_dir(HOME / "takes")
        self.lock = threading.RLock()

    def save(self, record, pcm):
        key = check_id(record["id"])
        with self.lock:
            save_file(self.root / f"{key}.wav", audio.wav(pcm))
            save_json(self.root / f"{key}.json", record)

    def read(self, key, suffix="wav"):
        path = self.root / f"{check_id(key)}.{suffix}"
        with self.lock:
            if not path.is_file() or path.is_symlink():
                raise StudioError("没有找到这段配音，可能已被删除。")
            return path.read_bytes()

    def history(self, start, count):
        with self.lock:
            files = sorted(self.root.glob("*.json"), key=lambda path: path.stat().st_mtime,
                           reverse=True)
            items = [json.loads(self.read(path.stem, "json")) for path in files[start:start + count]]
            return {"items": items, "total": len(files)}

    def delete(self, key):
        with self.lock:
            for ext in ("wav", "json"):
                (self.root / f"{check_id(key)}.{ext}").unlink(missing_ok=True)

    def review(self, key):
        """Keep the association on each take, so deleting a take deletes its metadata."""
        check_id(key)
        groups = {}
        with self.lock:
            for path in sorted(self.root.glob("*.json"), key=lambda p: p.stat().st_mtime):
                info = json.loads(self.read(path.stem, "json"))
                batch = info.get("batch")
                if batch and batch["key"] == key:
                    groups.setdefault(batch["index"], []).append(info)
        if not groups:
            raise StudioError("没有找到这一批配音。")
        return {"groups": [groups[i] for i in sorted(groups)]}

    def bundle(self, rows, gap, kind):
        if not isinstance(rows, list) or not 1 <= len(rows) <= 80 or not 0 <= gap <= 3000:
            raise StudioError("请选择 1 至 80 个片段，间隔最长 3 秒。")
        if kind not in {"wav", "zip", "srt"}:
            raise StudioError("不支持的导出格式。")
        pcm = bytearray()
        subtitles = []
        manifest = []
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as package:
            for index, row in enumerate(rows, 1):
                key = row["id"]
                data = self.read(key)
                info = json.loads(self.read(key, "json"))
                subtitle = " ".join(row.get("sub", "").split()) or info["text"]
                if len(subtitle) > 500:
                    raise StudioError("单句字幕太长。")
                if index > 1:
                    pcm.extend(bytes(gap * RATE * 2 // 1000))
                start = round(len(pcm) * 500 / RATE)
                pcm.extend(audio.decode_wav(data, limit=125))
                end = round(len(pcm) * 500 / RATE)
                if end > 900000:
                    raise StudioError("单次最多导出 15 分钟的音频，请分段导出。")
                subtitles.append(f"{index}\n{timestamp(start)} --> {timestamp(end)}\n{subtitle}\n\n")
                name = f"clips/{index:03d}.wav"
                line_id = str(row.get("source") or f"line-{index}")[:100]
                manifest.append(dict(id=line_id, file=name, sub=subtitle, tts=info["text"],
                                     start_ms=start, end_ms=end, seed=info["seed"],
                                     speed=info["speed"]))
                if kind == "zip":
                    package.writestr(name, data)
            captions = "".join(subtitles).encode("utf-8")
            if kind == "srt":
                return captions
            if kind == "wav":
                return audio.wav(pcm)
            package.writestr("voice.wav", audio.wav(pcm))
            package.writestr("voice.srt", captions)
            package.writestr("script.json", json.dumps({"lines": manifest, "gap_ms": gap},
                                                       ensure_ascii=False, indent=2))
        return output.getvalue()
