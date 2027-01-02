"""Model adapters. Only one inference thread may own the MLX model."""
import os
import threading
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from . import audio
from .settings import HOME, RATE, StudioError


def create_speech(folder, device):
    if device == "mlx":
        return Speech(folder)
    from .torch_engine import TorchSpeech
    return TorchSpeech(folder, device)


class Speech:
    def __init__(self, folder):
        if not folder:
            raise StudioError("请先安装合成模型。")
        os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                          HF_HOME=str(HOME / "hf"), TOKENIZERS_PARALLELISM="false")
        import mlx.core as mx
        import mlx.nn as nn
        from mlx_audio.tts.utils import load_model

        self.mx = mx
        self.model = load_model(str(folder))

        def eligible(name, layer):
            return (isinstance(layer, nn.Linear) and layer.weight.shape[1] % 64 == 0
                    and self.model.model_quant_predicate(name, layer))

        nn.quantize(self.model.talker, group_size=64, bits=4, class_predicate=eligible)
        mx.eval(self.model.parameters())
        self.current = None

    def forget(self):
        self.model._icl_cache.clear()
        self.current = None
        self.mx.clear_cache()

    def stream(self, text, profile, seed, cancel=None, language="Chinese"):
        # The upstream ICL cache has no eviction policy. Never share it across voices.
        if self.current != profile.key:
            self.forget()
            self.current = profile.key
        self.mx.random.seed(seed)
        chunks = self.model.generate(
            text=text, lang_code=language.lower(), ref_audio=self.mx.array(audio.samples(profile.pcm)),
            ref_text=profile.text, stream=True, streaming_interval=0.16,
            max_tokens=min(800, 54 + len(text) * 8), verbose=False
        )
        try:
            for part in chunks:
                if part.sample_rate != RATE:
                    raise StudioError("合成模型采样率异常，请重新校验模型。")
                chunk = audio.encode(np.asarray(part.audio, dtype=np.float32).reshape(-1))
                if chunk:
                    yield chunk
        finally:
            chunks.close()
            self.model.speech_tokenizer.decoder.reset_streaming_state()
            if profile.temporary:
                self.forget()


class Recognition:
    def __init__(self, folder):
        self.folder = Path(folder) if folder else None
        self.decoder = None
        self.lock = threading.Lock()

    def hear(self, pcm, *, temporary=False):
        if not self.folder:
            raise StudioError("尚未安装听写模型。")
        if len(pcm) < RATE // 2:
            raise StudioError("录音太短，请再说一次。")
        with self.lock:
            decoder = self.decoder
            if not decoder:
                import sherpa_onnx
                decoder = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                    model=str(self.folder / "model.int8.onnx"),
                    tokens=str(self.folder / "tokens.txt"),
                    num_threads=3, language="auto", use_itn=True, provider="cpu"
                )
                # A one-off reader check can borrow an existing decoder without
                # making a cold dictation model permanent.
                if not temporary:
                    self.decoder = decoder
            stream = decoder.create_stream()
            stream.accept_waveform(16000, resample_poly(audio.samples(pcm), 2, 3))
            decoder.decode_stream(stream)
            return stream.result.text.strip()
