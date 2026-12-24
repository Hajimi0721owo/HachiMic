"""One local player for all three sources. No history, startup or model downloads."""
import hashlib
import io
import re
import wave

from studio import client, settings
from .text import phrases


def available(voice):
    status = client.request("status")
    if not status.get("tts"):
        return False
    if voice == "kimi":
        if status.get("preset_source") != "bundled":
            return False
    elif not re.fullmatch("[a-f0-9]{32}", voice):
        return False
    return any(v["id"] == voice and v["preset"] == (voice == "kimi") for v in status["voices"])


def playable(wav, text):
    """Reject bad containers, silence, clipping and sustained high-amplitude hiss."""
    try:
        with wave.open(io.BytesIO(wav), "rb") as src:
            if src.getparams()[:3] != (1, 2, settings.RATE) or src.getcomptype() != "NONE":
                return False
            n = src.getnframes()
            if not .15 <= n / settings.RATE <= 1.5 + .5 * len(text):
                return False
            pcm = src.readframes(n)
    except (EOFError, wave.Error):
        return False
    if len(pcm) != n * 2:
        return False
    samples = memoryview(pcm).cast("h")
    if max(samples) - min(samples) < 500 or sum(abs(s) >= 32760 for s in samples) > .02 * n:
        return False
    crossings = sum(a * b < 0 and abs(a - b) > 1500 for a, b in zip(samples, samples[1:]))
    return crossings <= .32 * n


def checked_audio(voice, text):
    # No fixed seed. A second request gets a fresh sample from the same voice.
    for _ in range(2):
        if not available(voice):
            raise settings.StudioError("指定音色不可用。")
        result = client.render(dict(text=text, voice=voice, temporary=True), timeout=120)
        if (result.get("temporary") is not True or result.get("voice") != voice
                or result.get("text") != text):
            raise settings.StudioError("临时配音结果不匹配。")
        if result.get("warnings"):  # Includes transcription mismatches when ASR is available.
            continue
        wav = client.audio(result["id"])
        # A restarted studio could have a different local binding for the preset.
        if playable(wav, text) and (voice != "kimi" or available(voice)):
            return wav


def play(wav):
    import winsound
    winsound.PlaySound(wav, winsound.SND_MEMORY | winsound.SND_NODEFAULT)


def claim(file, key):
    import msvcrt

    # Windows releases this byte-range lock when the file closes, including on exit.
    file.seek(0)
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return False  # Prefer dropping an overlapping reply to speaking a stale queue.
    token = hashlib.sha256(key.encode()).hexdigest().encode("ascii")
    recent = file.read(4096).splitlines()
    if token in recent:
        return False
    file.truncate(0)
    file.write(b"\n".join(recent[-31:] + [token]) + b"\n")
    file.flush()
    return True


def narrate(key, text, voice, chinese_only):
    parts = phrases(text, chinese_only=chinese_only)
    if not parts or not available(voice):
        return
    with (settings.HOME / "agent-read-aloud.lock").open("a+b") as lock:
        if not claim(lock, key):
            return
        for part in parts:
            wav = checked_audio(voice, part)
            if wav:
                play(wav)
