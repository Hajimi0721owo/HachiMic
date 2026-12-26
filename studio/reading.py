"""Short-lived foreground reader. All operations require the CLI control header."""
import base64
import re
import secrets
import threading
import time

from .settings import RATE, StudioError

TTL = 15 * 60
HEARTBEAT = 5
JOB_LIMIT = 120
CHUNK_BYTES = RATE * 2 // 4
# Deliberately narrow: reject the whole message instead of editing or summarizing it.
PROSE = re.compile(r"[一-鿿A-Za-z0-9 ，。、！？；,.!?;]{1,240}")
OPAQUE = re.compile(r"[A-Za-z0-9]\.[A-Za-z0-9]|[A-Za-z0-9]{16}")
SENSITIVE = re.compile(
    r"密码|口令|密钥|秘[密钥]|私钥|凭证|令牌|验证码|助记词|银行卡|账号|帐号|身份证|"
    r"隐私|保密|机密|内部|联系方式|地址|住址|电话|手机|邮箱|邮件|登录|授权码|"
    r"passw|passwd|pin|token|secret|credential|key|bearer|auth|cookie|session|private|"
    r"confidential|otp|phone|mail|https?|www|recoveryphrase|seedphrase",
    re.IGNORECASE,
)


def safe_text(text):
    if not isinstance(text, str) or not PROSE.fullmatch(text):
        return False
    if not re.search(r"[一-鿿A-Za-z]", text) or text[-1] not in "。！？.!?":
        return False
    compact = re.sub(r"[^一-鿿A-Za-z0-9]", "", text)
    return (not OPAQUE.search(text) and not SENSITIVE.search(compact)
            and sum(c.isdigit() or c in "零〇一二三四五六七八九幺" for c in text) <= 3)


def is_digest(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


class Reader:
    """Single listener, no backlog. Check the grant before the hook sends any text."""
    def __init__(self):
        self.lock = threading.Lock()
        self.owner = self.job = self.renders = None

    def _discard(self):
        job, self.job = self.job, None
        if job is not None:
            job.cancel.set()
            job.clear_audio()
            job.result.clear()
            job.text = job.transcript = job.error = ""

    def _clear(self):
        self._discard()
        if self.renders is not None:
            self.renders.release_reader(self.owner)
            self.renders = None
        self.owner = self.scope = self.grant = None
        self.seen = set()

    def _expire(self, now):
        if not self.owner:
            return
        job = self.job
        if (now >= self.deadline or now - self.pulse >= HEARTBEAT
                or (job and (job.cancel.is_set() or now - job.created >= JOB_LIMIT))):
            self._clear()

    def expire(self):
        with self.lock:
            self._expire(time.monotonic())

    def _offer(self, data, renders):
        turn = data.get("turn")
        if (data.get("scope") != self.scope or not is_digest(turn)
                or turn in self.seen or len(self.seen) >= 256):
            return {}
        if data["op"] == "check":
            if self.job:
                self.seen.add(turn)
                return {}
            return {"grant": self.grant}
        if data.get("grant") != self.grant:
            return {}
        self.seen.add(turn)
        if not self.job and safe_text(data.get("text")):
            body = dict(text=data["text"], voice="kimi", temporary=True)
            if self.mode == "cuda":
                body["stream_preview"] = True
            try:
                self.job = renders.submit(body, reader=self)
            except Exception:
                self._clear()
                raise
        return {}

    def failed(self, job):
        # A cancelled worker may finish after a new listener has taken over.
        with self.lock:
            if job is self.job:
                self._clear()

    def finish(self, job, result):
        with self.lock:
            if job is not self.job:
                raise InterruptedError
            self._expire(time.monotonic())
            job.check()
            if not self._valid(job, result):
                self._clear()
                raise InterruptedError
            job.result = result
            job.state = "done"

    def _valid(self, job, result):
        duration = result.get("duration")
        return (result.get("warnings") == [] and result.get("id") == job.id
                and result.get("text") == job.text and result.get("temporary") is True
                and type(duration) in (int, float) and 0 < duration <= JOB_LIMIT
                and result.get("voice") == "kimi" and self._transcript_ok(result))

    def _poll(self, now):
        self.pulse = now
        job = self.job
        if not job:
            return dict(active=True, job=None)
        if job.state in {"queued", "loading", "generating", "checking"}:
            return dict(active=True, job=None)
        result = job.result
        if job.state != "done" or not self._valid(job, result):
            self._clear()
            return {}
        return dict(active=True, job=job.id, duration=result["duration"])

    def _chunk(self, data, renders, now):
        # Never look up an arbitrary job id. Only this lease's current turn is readable.
        job = self.job
        offset = data.get("offset")
        original = data.get("original") is True
        if ((not self.mode and not original) or job is None or data.get("id") != job.id
                or type(offset) is not int or offset < 0 or offset % 2):
            return {}
        state = self._poll(now)
        if not state:
            return {}
        complete = state["job"] == job.id
        source = job.audio if original else job.playback
        if (original and not complete) or offset > len(source):
            return {}
        if not original and self.mode == "cuda" and not offset:
            preview = getattr(renders.engine, "preview", None)
            if renders.engine and not (preview and preview.available):
                return dict(active=True, id=job.id, fallback=True)
        # Transient playback buffers only grow. Slicing copies a bounded range.
        pcm = bytes(source[offset:offset + CHUNK_BYTES])
        return dict(active=True, id=job.id, offset=offset, pcm=base64.b64encode(pcm).decode("ascii"),
                    original=original, complete=complete, eof=complete and offset + len(pcm) == len(source))

    def _open(self, data, renders, now, cuda):
        scope = data.get("scope")
        if self.owner or not is_digest(scope):
            raise StudioError("朗读授权无效或已有朗读窗口。")
        self.owner = secrets.token_hex(32)
        self.grant = secrets.token_hex(32)
        self.scope = scope
        self.seen = set()
        self.pulse = now
        self.deadline = now + TTL
        self.mode = None
        self.renders = renders
        self.keep = data.get("resident") is True
        reply = {"owner": self.owner}
        if data.get("stream") is True:
            if renders.recognition.folder:
                reply["reason"] = "dictation"
            elif renders.device == "mlx":
                self.mode = "mlx"
            elif renders.device == "cuda" and cuda:
                self.mode = "cuda"
            reply["mode"] = self.mode or "full"
        if self.keep:
            reply["resident"] = renders.warmup(reader=self.owner)
        return reply

    def handle(self, data, renders, *, cuda=False):
        with self.lock:
            now = time.monotonic()
            self._expire(now)
            op = data.get("op")
            if op == "open":
                return self._open(data, renders, now, cuda)
            if not self.owner:
                return {}
            if op in {"check", "offer"}:
                return self._offer(data, renders)
            if data.get("owner") != self.owner:
                return {}
            if op == "close":
                self._clear()
            elif op == "done" and self.job and data.get("id") == self.job.id:
                if self.job.state != "done":
                    self._clear()
                    return {}
                self._discard()
                if not self.keep:
                    renders.release_reader(self.owner)
            elif op == "chunk":
                return self._chunk(data, renders, now)
            elif op == "poll":
                state = self._poll(now)
                if self.mode and state and self.job and not state["job"]:
                    state["stream_id"] = self.job.id
                    if self.mode == "mlx":
                        state["cold"] = self.job.cold
                if self.keep and state:
                    state["loaded"] = renders.engine is not None
                    state["warming"] = renders.warming
                return state
            return {}

    def _transcript_ok(self, result):
        if not self.renders.recognition.folder:
            return True
        from .audio import normalized
        heard = result.get("heard")
        return isinstance(heard, str) and bool(heard) and normalized(heard) == normalized(self.job.text)
