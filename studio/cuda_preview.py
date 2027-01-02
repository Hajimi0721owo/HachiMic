"""Optional low latency preview for the pinned 12.5-frame/s Qwen codec.

Preview PCM is approximate. Ordinary WAV exports never take this path.
The Studio worker owns all tensors. No audio device is touched.
"""
import logging

import numpy as np

from . import audio
from .settings import StudioError


class Window:
    frames = 90
    samples = 1920

    def __init__(self, torch, decoder):
        if decoder.total_upsample != self.samples:
            raise ValueError("Unsupported codec stride")
        self.codes = torch.zeros(1, 16, self.frames, dtype=torch.long, device="cuda")
        stream = torch.cuda.Stream()
        stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(stream):
            decoder(self.codes)
            decoder(self.codes)
        stream.synchronize()
        self.graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(self.graph, stream=stream):
            self.wave = decoder(self.codes).float().reshape(-1)

    def decode(self, codes, n):
        self.codes[0].copy_(codes[-self.frames:].T)
        self.graph.replay()
        x = self.wave[-n * self.samples:].cpu().numpy()
        if not np.isfinite(x).all():
            raise ValueError("Nonfinite preview")
        return audio.encode(x)


class ShortWindow(Window):
    # A 3 s reference has ~37 frames. Use real context, never pad or repeat the speaker.
    frames = 48


class Preview:
    def __init__(self, engine):
        self.engine = engine
        self.window = None
        self.short_window = None
        self.disabled = False

    @property
    def available(self):
        return (not self.disabled and self.engine.main_graph != "fallback"
                and self.engine.cuda_graph in ("pending", "active"))

    def stream(self, text, voice, seed, cancel, emit, language="Chinese"):
        engine = self.engine
        model = engine.model.model
        torch = engine.torch
        codes = []
        sent = 0
        next_frame = 12
        # Initial small chunks, then up to 16 new frames with at least 32 context frames.
        sizes = iter((2, 4, 6, 10, 14))
        stopped = False

        def after_step(module, args, result):
            nonlocal sent, next_frame, stopped
            if stopped or self.disabled:
                return
            try:
                ids = result.hidden_states[-1]
                if ids is None:
                    # An SDK retry starts a new prefill. Never re-emit a prefix.
                    if codes:
                        stopped = True
                    return
                if engine.main_graph != "active" or engine.cuda_graph != "active":
                    stopped = True
                    return
                codes.append(ids)
                n = len(codes)
                if n < next_frame:
                    return
                ref = engine._prompt[0].ref_code
                if ref is None or ref.shape[0] < 36:
                    stopped = True
                    return
                # References too short to reach the regular window by step 32 used to
                # fall back to a full render. Only the transient preview uses this graph.
                short = ref.shape[0] + 32 < Window.frames
                size = ShortWindow.frames if short else Window.frames
                if n + ref.shape[0] < size:
                    return
                if short:
                    if self.short_window is None:
                        self.short_window = ShortWindow(torch, model.speech_tokenizer.model.decoder)
                    window = self.short_window
                else:
                    if self.window is None:
                        self.window = Window(torch, model.speech_tokenizer.model.decoder)
                    window = self.window
                batch = torch.cat([ref[-size:], *codes[-size:]], dim=0)
                chunk = window.decode(batch, n - sent)
            except (ValueError, RuntimeError, TypeError, AttributeError, IndexError, OSError, MemoryError):
                self.disabled = True
                self.window = self.short_window = None
                logging.warning("Preview unavailable, using complete waveform")
                return
            emit(chunk)
            sent = n
            next_frame = n + next(sizes, 16)

        hook = model.talker.register_forward_hook(after_step)
        try:
            complete = b"".join(engine.stream(text, voice, seed, cancel, language=language))
            offset = sent * Window.samples * 2
            if offset > len(complete):
                raise StudioError("试听合成长度不一致，请关闭流式预览后重试。")
            if complete[offset:]:
                emit(complete[offset:])
            return complete, bool(sent)
        finally:
            hook.remove()
            for window in (self.window, self.short_window):
                if window is not None:
                    with torch.inference_mode():
                        window.codes.zero_()
                        window.wave.zero_()
