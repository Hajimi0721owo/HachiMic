"""Deterministic MLX timing replay. No driver, model, service or real recording."""
import base64
import threading
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from studio import audio, reader_output, reader_stream, reading
from studio.settings import RATE

# Measured packet arrival times (microseconds). Only timing and sizes are reused.
COLD = (
    8530450, 8591690, 8652010, 8716810, 8747330, 8810560, 8871740, 8934590, 8997810,
    9062720, 9121730, 9179030, 9241240, 9301340, 9363530, 9425060, 9520390, 9584360,
    9615900, 9675780, 9734760, 9798600, 9859900, 9917130, 9978950, 10042100, 10074490,
    10138270, 10215610, 10279830, 10344140, 10408250, 10439310, 10500990, 10559010, 10617140,
)
WARM = (
    701960, 760470, 821620, 907370, 1019260, 1082790, 1146780, 1208130, 1269690,
    1330210, 1391680, 1456010, 1517970, 1595160, 1659000, 1720360, 1810640, 1868250,
    1929840, 1993240, 2023910, 2083980, 2143130, 2203810, 2265700, 2326810, 2390820,
    2450310, 2511070, 2575590, 2634980, 2697320, 2759820, 2819850, 2882250, 3000000,
)


def waveform(frames):
    # Changing pitch and syllabic envelope with natural zeros. Count gaps by
    # actual bytes consumed, never by treating a zero sample as a dropout.
    seconds = np.arange(frames) / RATE
    pitch = 185 + 32 * np.sin(9 * seconds)
    phase = 2 * np.pi * np.cumsum(pitch) / RATE
    envelope = np.maximum(0, np.sin(25 * (seconds - 0.09))) ** 2
    return audio.encode((0.44 * np.sin(phase) + 0.17 * np.sin(phase * 2)) * envelope)


class MemoryClock:
    def __init__(self, cold, delay=0, pause=0, interrupt=False):
        arrivals = COLD if cold else WARM
        self.cold = cold
        self.ready = (10720240 if cold else 3000910) + delay
        self.packets = []
        frames = 4080 if cold else 2880
        for index, stamp in enumerate(arrivals):
            if index:
                frames += 3840
                stamp += delay
            self.packets.append((stamp, frames * 2))
        self.reference = waveform(frames)
        self.interrupt = interrupt
        self.pause = pause
        self.now = 0
        self.first_packet = self.first_write = self.callback = None
        self.buffer = bytearray()
        self.lock = threading.Lock()
        self.failed = self.started = False
        self.received = bytearray()
        self.padding = self.gap_frames = self.peak = 0
        self.closed = []

    def advance(self, seconds):
        target = self.now + round(seconds * 1_000_000)
        if target > 25_000_000:
            raise AssertionError("playback did not finish")
        while self.callback is not None and self.callback <= target:
            block = bytearray(30)
            before = len(self.buffer)
            reader_output.MacOutput._fill(self, block, 15, None, SimpleNamespace(output_underflow=False))
            used = before - len(self.buffer)
            if used:
                self.received.extend(block[:used])
                self.gap_frames += self.padding
                self.padding = 0
            self.padding += 15 - used // 2
            self.callback += 625
        self.now = target

    def request(self, route, data):
        if route != "reading" or data["op"] != "chunk":
            raise AssertionError("unexpected request")
        latency = 1250
        if self.started or self.first_write is not None:
            latency += self.pause
            self.pause = 0
        self.advance(latency / 1_000_000)
        if self.interrupt and self.started:
            raise KeyboardInterrupt
        end = max((end for stamp, end in self.packets if stamp <= self.now), default=0)
        offset = data["offset"]
        chunk = self.reference[offset:min(end, offset + reading.CHUNK_BYTES)]
        if chunk and self.first_packet is None:
            self.first_packet = self.now
        complete = self.now >= self.ready
        return dict(active=True, id=data["id"], offset=offset, pcm=base64.b64encode(chunk),
                    complete=complete, eof=complete and offset + len(chunk) == len(self.reference))

    def queued(self):
        return len(self.buffer)

    def write(self, pcm):
        if self.first_write is None:
            self.first_write = self.now
            self.callback = self.now + 625
        self.buffer.extend(pcm)
        self.peak = max(self.peak, len(self.buffer))

    def close(self, drain):
        self.closed.append(drain)
        self.buffer.clear()

    def run(self):
        clock = SimpleNamespace(monotonic=lambda: self.now / 1_000_000, sleep=self.advance)
        with patch.object(reader_stream, "time", clock), \
                patch.object(reader_stream, "open_output", return_value=self), \
                patch.object(reader_stream.client, "request", self.request):
            return reader_stream.stream_turn("owner", "job", cold=self.cold)


class ClockChecks(TestCase):
    def test_cold_initial_delay_and_producer_jitter(self):
        for delay, pause in [(0, 0), (120000, 0), (150000, 0), (180000, 0),
                             (0, 140000), (0, 150625), (0, 165000), (180000, 165000)]:
            with self.subTest(delay=delay, pause=pause):
                clock = MemoryClock(True, delay, pause)
                self.assertTrue(clock.run())
                self.assertEqual(clock.closed, [True])
                self.assertLess(clock.first_write - clock.first_packet, 100000 + delay)
                self.assertLess(clock.first_write, clock.ready)
                self.assertLessEqual(clock.peak, 320 * 48)
                self.assertEqual(clock.gap_frames, 0)
                self.assertEqual(clock.received, clock.reference)

    def test_warm_start_and_interrupt(self):
        warm = MemoryClock(False)
        self.assertTrue(warm.run())
        self.assertLess(warm.first_write - warm.first_packet, 60000)
        self.assertLessEqual(warm.peak, 160 * 48)
        self.assertEqual(warm.gap_frames, 0)
        self.assertEqual(warm.received, warm.reference)
        stop = MemoryClock(True, interrupt=True)
        with self.assertRaises(KeyboardInterrupt):
            stop.run()
        self.assertEqual(stop.closed, [False])
        self.assertTrue(stop.received and stop.reference.startswith(stop.received))
        self.assertFalse(stop.buffer)
        self.assertLess(stop.now - stop.first_write, 30000)
