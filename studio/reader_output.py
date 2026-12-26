"""Foreground, bounded 24 kHz mono PCM16 playback. No device access on import."""
import ctypes
import sys
import threading

from .settings import RATE


class MacOutput:
    def __init__(self):
        import sounddevice
        self.buffer = bytearray()
        self.lock = threading.Lock()
        self.started = False
        self.failed = False
        self.stream = sounddevice.RawOutputStream(
            samplerate=RATE, channels=1, dtype="int16", callback=self._fill,
        )

    def _fill(self, output, frames, timing, status):
        # Never block the audio thread waiting on the network. Retain the cursor
        # on starvation so newly arrived samples resume at the exact next byte.
        if status.output_underflow and self.started:
            self.failed = True
        with self.lock:
            size = min(len(self.buffer), frames * 2) if not self.failed else 0
            if size:
                self.started = True
                output[:size] = bytes(self.buffer[:size])
                del self.buffer[:size]
            if size < frames * 2:
                output[size:] = bytes(frames * 2 - size)

    def queued(self):
        if self.failed or not self.stream.active:
            raise OSError("audio interrupted")
        with self.lock:
            return len(self.buffer)

    def write(self, pcm):
        first = not self.started and not self.stream.active
        with self.lock:
            self.buffer.extend(pcm)
        if first:
            self.stream.start()

    def close(self, drain):
        try:
            if drain:
                self.stream.stop()
            else:
                self.stream.abort()
        finally:
            try:
                self.stream.close()
            finally:
                with self.lock:
                    self.buffer.clear()


class WaveFormat(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("tag", ctypes.c_uint16), ("channels", ctypes.c_uint16),
        ("rate", ctypes.c_uint32), ("bytes_per_second", ctypes.c_uint32),
        ("alignment", ctypes.c_uint16), ("bits", ctypes.c_uint16), ("extra", ctypes.c_uint16),
    ]


class WaveHeader(ctypes.Structure):
    _fields_ = [
        ("data", ctypes.c_void_p), ("length", ctypes.c_uint32), ("recorded", ctypes.c_uint32),
        ("user", ctypes.c_size_t), ("flags", ctypes.c_uint32), ("loops", ctypes.c_uint32),
        ("next", ctypes.c_void_p), ("reserved", ctypes.c_size_t),
    ]


class WindowsOutput:
    """WinMM owns each header and its backing bytes until WHDR_DONE or reset."""
    def __init__(self):
        self.api = ctypes.WinDLL("winmm.dll", winmode=0x800)  # System32 only
        self.handle = ctypes.c_void_p()
        self.buffers = []
        self.started = False
        fmt = WaveFormat(1, 1, RATE, RATE * 2, 2, 16, 0)
        if self.api.waveOutOpen(ctypes.byref(self.handle), -1, ctypes.byref(fmt), 0, 0, 0):
            raise OSError("no PCM output")

    def _call(self, fn, header):
        if fn(self.handle, ctypes.byref(header), ctypes.sizeof(header)):
            raise OSError("wave output failed")

    def queued(self):
        while self.buffers and self.buffers[0][0].flags & 1:
            self._call(self.api.waveOutUnprepareHeader, self.buffers[0][0])
            self.buffers.pop(0)
        return sum(header.length for header, _ in self.buffers)

    def write(self, pcm):
        # Short headers let the producer top up before the entire queue runs dry.
        step = RATE * 2 * 40 // 1000
        for start in range(0, len(pcm), step):
            self._submit(pcm[start:start + step])

    def _submit(self, pcm):
        block = ctypes.create_string_buffer(pcm)
        header = WaveHeader(ctypes.addressof(block), len(pcm))
        self._call(self.api.waveOutPrepareHeader, header)
        self.buffers.append((header, block))
        self._call(self.api.waveOutWrite, header)
        self.started = True

    def close(self, drain):
        try:
            if self.buffers:
                if self.api.waveOutReset(self.handle):
                    raise OSError("reset failed")
                while self.buffers:
                    self._call(self.api.waveOutUnprepareHeader, self.buffers[-1][0])
                    self.buffers.pop()
        finally:
            self.api.waveOutClose(self.handle)


def open_output():
    if sys.platform == "darwin":
        return MacOutput()
    if sys.platform == "win32":
        return WindowsOutput()
    raise OSError("unsupported output")
