"""An opt-in, in-memory mailbox between one browser tab and its local Agent."""
import secrets
import threading
import time

from .library import validate_text
from .settings import StudioError


class Bridge:
    def __init__(self):
        self.rooms = {}
        self.lock = threading.RLock()

    def expire(self):
        with self.lock:
            for key, room in list(self.rooms.items()):
                if time.monotonic() - room["seen"] > 120:
                    del self.rooms[key]

    def start(self):
        with self.lock:
            self.expire()
            if len(self.rooms) >= 8:
                raise StudioError("对话窗口太多，请先结束其他对话。")
            session = secrets.token_hex(6)
            self.rooms[session] = dict(seen=time.monotonic(), pending=None, reply=None,
                                       waiting=0, progress=None, paired=False, serial=0)
            return dict(session=session)

    def _room(self, key):
        if key not in self.rooms:
            raise StudioError("对话已结束，请在工作室重新发起。")
        return self.rooms[key]

    def browser(self, action, body):
        with self.lock:
            key = body["session"]
            room = self._room(key)
            room["seen"] = time.monotonic()
            if action == "end":
                del self.rooms[key]
                return {}
            if action == "send":
                if room["pending"]:
                    raise StudioError("上一句还没有被接收，请先让 AI 开始听。")
                room["serial"] += 1
                room["pending"] = dict(text=validate_text(body["text"], 2000),
                                       turn=room["serial"], playback=room["progress"])
                room["reply"] = None
            if action == "playback":
                if body["state"] not in {"stopped", "finished", "playing", "failed"}:
                    raise StudioError("未知的播放状态。")
                room["progress"] = dict(state=body["state"], played_ms=int(body["played_ms"]))
            return dict(waiting=room["waiting"] > time.monotonic(), paired=room["paired"],
                        pending=bool(room["pending"]), reply=room["reply"])

    def agent(self, action, body):
        with self.lock:
            room = self._room(body["session"])
            room["paired"] = True
            if action == "reply":
                if room["pending"] or body.get("turn") != room["serial"]:
                    raise StudioError("用户已插话，请先接收最新一轮。")
                room["reply"] = dict(id=secrets.token_hex(8), text=validate_text(body["text"], 300))
                room["progress"] = None
                return dict(delivered=True)
            if action == "listen":
                item = room["pending"]
                room["pending"] = None
                room["waiting"] = 0 if item else time.monotonic() + 3
                return {"message": item}
            raise StudioError("未知的 Agent 操作。")
