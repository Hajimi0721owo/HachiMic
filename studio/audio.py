"""24 kHz mono PCM16 is the single interchange format in the studio."""
import io
import os
import re
import shutil
import subprocess
import unicodedata
import wave
from difflib import SequenceMatcher

import numpy as np
from scipy.signal import resample_poly

from .settings import RATE, StudioError


def wav(pcm):
    result = io.BytesIO()
    with wave.open(result, "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes(pcm)
    return result.getvalue()


def samples(pcm):
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768


def encode(data):
    return (data.clip(-1, 1) * 32767).astype("<i2").tobytes()


def decode_wav(raw, limit=30):
    try:
        with wave.open(io.BytesIO(raw)) as reader:
            rate = reader.getframerate()
            channels = reader.getnchannels()
            if reader.getsampwidth() != 2 or channels not in (1, 2) or rate not in (
                8000, 12000, 16000, 22050, 24000, 32000, 44100, 48000, 96000
            ):
                raise StudioError("请选择 16 位单声道或双声道 WAV。")
            if reader.getnframes() > rate * limit:
                raise StudioError(f"音频最长 {limit} 秒，请先截取片段。")
            pcm = reader.readframes(reader.getnframes())
    except (wave.Error, EOFError) as error:
        raise StudioError("音频损坏或格式不匹配，请使用 WAV。") from error
    if not pcm or len(pcm) % (channels * 2):
        raise StudioError("音频不完整。")
    if channels == 1 and rate == RATE:
        return pcm
    data = samples(pcm).reshape(-1, channels).mean(axis=1)
    if rate != RATE:
        data = resample_poly(data, RATE, rate)
    return encode(data)


def prepare_reference(pcm):
    if not 3 * RATE * 2 <= len(pcm) <= 20 * RATE * 2:
        raise StudioError("请提供 3 到 20 秒的清晰单人录音。")
    data = samples(pcm)
    if np.mean(np.abs(data) >= 0.995) > 0.01:
        raise StudioError("录音有爆音，请离麦克风远一些重试。")
    rms = frame_levels(data)
    active = np.flatnonzero(rms > max(0.008, np.percentile(rms, 95) * 0.08))
    if len(active) < 150:
        raise StudioError("没有听到足够清晰的说话声，请靠近麦克风再试。")
    head = max(0, active[0] - 12) * (RATE // 100)
    tail = (active[-1] + 16) * (RATE // 100)
    data = data[head:tail].copy()
    data *= min(8, 0.9 / np.max(np.abs(data)))
    return encode(data)


def frame_levels(data):
    width = RATE // 100
    frames = data[:len(data) // width * width].reshape(-1, width)
    return np.sqrt(np.mean(frames ** 2, axis=1))


def segments(text, limit=90):
    """Prefer a full sentence, then a clause. Don't split a number or an English word."""
    for paragraph in text.splitlines():
        rest = paragraph.strip()
        while len(rest) > limit:
            split = 0
            for punctuation in ("。！？!?；;", "，,：:、", " "):
                split = max(rest.rfind(c, 0, limit) for c in punctuation) + 1
                if split >= limit // 3:
                    break
            if split < limit // 3:
                split = limit
                while split > 1 and rest[split-1:split+1].isascii() and rest[split-1:split+1].isalnum():
                    split -= 1
                if split == 1:
                    raise StudioError("连续英文或数字过长，请加入空格或标点。")
            yield rest[:split].strip()
            rest = rest[split:].strip()
        if rest:
            yield rest


def trim_start(pcm):
    """Hold the lead-in until onset. Retain 90 ms for quiet consonants and breaths."""
    active = np.flatnonzero(frame_levels(samples(pcm)) > 0.008)
    if not len(active):
        return None
    return pcm[max(0, active[0] - 9) * (RATE // 100) * 2:]


def trim_end(pcm):
    active = np.flatnonzero(frame_levels(samples(pcm)) > 0.004)
    if not len(active):
        return pcm
    return pcm[:(active[-1] + 14) * (RATE // 100) * 2]


def normalized(text):
    # SenseVoice applies inverse text normalization, including years and percentages.
    text = unicodedata.normalize("NFKC", text).lower()
    text = text.translate(str.maketrans("零〇一二三四五六七八九", "00123456789"))
    text = re.sub(r"([1-9])百(?![0-9十])", r"\g<1>00", text)
    text = re.sub(r"([1-9])十([1-9])", r"\1\2", text)
    text = re.sub(r"([1-9])十", r"\g<1>0", text)
    text = re.sub(r"百分之([0-9]+)", r"\1%", text)
    return re.sub(r"[^a-z0-9一-鿿%]", "", text)


def tempo(pcm, speed):
    if speed == 1:
        return pcm
    binary = shutil.which("ffmpeg")
    if not binary:
        raise StudioError("变速需要 FFmpeg，请先选择原速。")
    fmt = ["-f", "s16le", "-ar", str(RATE), "-ac", "1"]
    command = [binary, "-v", "error", *fmt, "-i", "pipe:0",
               "-af", f"atempo={speed}", *fmt, "pipe:1"]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    return subprocess.run(command, input=pcm, capture_output=True, check=True,
                          timeout=30, creationflags=flags).stdout


def quality(pcm, text, heard=None):
    levels = frame_levels(samples(pcm))
    active = np.flatnonzero(levels > 0.015)
    if len(active) < 8:
        raise StudioError("这次声音太弱，请换一段录音或重新生成。")
    warnings = []
    if re.search(r"喵[。！!?？~～…，、.]*$", text):
        tail = levels[max(0, active[-1] - 85):active[-1] + 1]
        pauses = np.diff(np.flatnonzero(tail >= 0.015)) - 1
        if pauses.size and pauses.max() >= 10:
            warnings.append("句尾可能断拍")
    if heard is not None:
        if SequenceMatcher(None, normalized(text), normalized(heard)).ratio() < 0.78:
            warnings.append("请核对读音")
    return warnings
