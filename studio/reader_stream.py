"""Early audio for a single authorized final reply. Never retry a spoken prefix."""
import base64
import re
import time

from . import client
from .reader_output import open_output
from .reading import CHUNK_BYTES, JOB_LIMIT
from .settings import RATE

PREBUFFER = RATE * 2 * 160 // 1000
# MLX usually delivers another 160 ms at a time. Let a cold voice accumulate
# a second packet, including the case where trimming left only a 90 ms lead.
COLD_START = RATE * 2 * 240 // 1000
COLD_QUEUE = 2 * PREBUFFER
TICK = 0.025


def read_chunk(owner, key, offset, *, original=False):
    request = dict(op="chunk", owner=owner, id=key, offset=offset)
    if original:
        request["original"] = True
    state = client.request("reading", request)
    if state.get("active") is not True or state.get("id") != key:
        raise RuntimeError("reading expired")
    if original and (state.get("original") is not True or state.get("complete") is not True):
        raise ValueError("unchecked audio")
    if not offset and state.get("fallback") is True:
        if original:
            raise ValueError("missing original")
        return None
    pcm = base64.b64decode(state["pcm"], validate=True)
    if (state["offset"] != offset or len(pcm) % 2 or len(pcm) > CHUNK_BYTES
            or offset + len(pcm) > RATE * 2 * JOB_LIMIT
            or type(state["complete"]) is not bool or type(state["eof"]) is not bool
            or (state["eof"] and not state["complete"])):
        raise ValueError("invalid audio response")
    return pcm, state["complete"], state["eof"]


def play_checked(owner, key, duration):
    """Validate the entire original in memory, including the final short packet."""
    if (not re.fullmatch("[0-9a-f]{32}", key) or type(duration) not in (int, float)
            or not 0 < duration <= JOB_LIMIT):
        raise ValueError("invalid job")
    pcm = bytearray()
    while True:
        data, _, eof = read_chunk(owner, key, len(pcm), original=True)
        if not data:
            raise ValueError("incomplete original")
        pcm.extend(data)
        if eof:
            break
    if abs(duration - len(pcm) / (2 * RATE)) > 0.001:
        raise ValueError("invalid duration")
    if not _play(owner, key, pcm, PREBUFFER, PREBUFFER):
        raise RuntimeError("output unavailable")


def stream_turn(owner, key, *, cold=False):
    """False allows the same job's checked original, only before any audio starts."""
    start = COLD_START if cold else PREBUFFER
    capacity = COLD_QUEUE if cold else PREBUFFER
    return _play(owner, key, None, start, capacity)


def _play(owner, key, original, start, capacity):
    output = None
    submitted = drained = False
    pending = bytearray() if original is None else original
    offset = len(pending)
    deadline = time.monotonic() + JOB_LIMIT
    last_progress = time.monotonic()
    last_queued = 0
    warned = False
    try:
        while time.monotonic() < deadline:
            if original is None:
                packet = read_chunk(owner, key, offset)
                if packet is None:
                    return False
                data, complete, eof = packet
                if complete and not submitted:
                    return False
                pending.extend(data)
                offset += len(data)
            else:
                # Revalidate the lease at the end offset, including after opening.
                data, _, eof = read_chunk(owner, key, offset, original=True)
                if data or not eof:
                    raise ValueError("original changed")
            if output is None:
                if original is None and len(pending) < PREBUFFER:
                    time.sleep(TICK)
                    continue
                try:
                    output = open_output()
                except Exception:  # Optional driver errors include PortAudio-specific exceptions.
                    return False
                # Opening a device can block. Recheck the lease before delivering audio.
                continue
            if not submitted and original is None and len(pending) < start:
                time.sleep(TICK)
                continue

            queued = output.queued() if submitted else 0
            if submitted and not queued and not pending and eof:
                drained = True
                return True
            if queued < last_queued:
                last_progress = time.monotonic()
            if submitted and time.monotonic() - last_progress > 5:
                raise RuntimeError("stream stalled")
            last_queued = queued
            if submitted and not queued and not eof and len(pending) < PREBUFFER:
                if not warned:
                    print("合成暂时跟不上播放，正在重新缓冲。")
                    warned = True
            elif pending and queued < capacity:
                size = min(len(pending), capacity - queued)
                try:
                    output.write(bytes(pending[:size]))
                except Exception:
                    # Close before deciding: a driver callback may have consumed
                    # samples even when the first start() reported an error.
                    failed, output = output, None
                    failed.close(False)
                    if submitted or failed.started:
                        raise
                    return False
                submitted = True
                last_queued += size
                last_progress = time.monotonic()
                del pending[:size]
            time.sleep(TICK)
        raise RuntimeError("stream deadline")
    finally:
        pending.clear()
        if output is not None:
            output.close(drained)
