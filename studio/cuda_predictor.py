"""Replay the fixed 15-code residual prediction in Qwen3-TTS 0.6B / 1.7B.

One worker owns the model. Only the inner predictor has a fixed shape. The
outer talker, its cancellation hook, text conditioning and codec stay in the SDK.
1.7B uses the same predictor geometry; only the talker hidden width fed into
its small-to-MTP projection changes (1024 -> 2048).

Speed patch (2026-12-28): inside the captured graph use the fused CUDA
RMSNorm and cuDNN's fused GQA attention instead of the SDK's multi-kernel
float32 expansion and math fallback. The captured graph is still verified
against the same eager operators on the first real frame (codes + RNG state).
"""
import logging
from contextlib import contextmanager
from importlib import metadata
from types import SimpleNamespace

_OPTIONS = dict(max_new_tokens=15, do_sample=True, top_p=1.0, top_k=50,
                temperature=0.9, output_hidden_states=True, return_dict_in_generate=True)
_TALKER_WIDTH = {"0b6": 1024, "1b7": 2048}


@contextmanager
def _fused_norms(torch, predictor):
    """Temporarily replace every predictor RMSNorm forward with F.rms_norm."""
    model = predictor.model
    modules = []
    for layer in model.layers:
        attn = layer.self_attn
        modules.extend((layer.input_layernorm, layer.post_attention_layernorm,
                        attn.q_norm, attn.k_norm))
    modules.append(model.norm)
    saved = []
    try:
        for module in modules:
            weight = module.weight
            eps = module.variance_epsilon
            dim = weight.shape[0]

            def forward(hidden, _w=weight, _e=eps, _d=dim):
                return torch.nn.functional.rms_norm(hidden, (_d,), _w, _e)

            saved.append((module, module.forward))
            module.forward = forward
        yield
    finally:
        for module, original in saved:
            module.forward = original


@contextmanager
def _fast_context(torch, predictor):
    """Operators used inside the captured predictor graph."""
    from torch.nn.attention import sdpa_kernel, SDPBackend
    with _fused_norms(torch, predictor):
        with sdpa_kernel([SDPBackend.CUDNN_ATTENTION]):
            yield


def _frame(torch, predictor, x):
    # One unpadded sample. SDPA applies causal attention for the initial pair;
    # each subsequent query sees exactly the prefix in this frame's fresh KV cache.
    tokens = []
    cache = None
    for step in range(15):
        out = predictor(
            inputs_embeds=x if not step else None,
            input_ids=tokens[-1] if step else None,
            attention_mask={"full_attention": None},
            past_key_values=cache, use_cache=True,
            generation_steps=step, return_dict=True,
        )
        cache = out.past_key_values
        # Mirror the pinned Transformers temperature, top-k (including ties)
        # and multinomial sampler without changing CUDA RNG consumption.
        logits = out.logits[:, -1, :].float() / 0.9
        cutoff = torch.topk(logits, 50).values[:, -1:]
        scores = logits.masked_fill(logits < cutoff, -float("inf"))
        tokens.append(torch.multinomial(scores.softmax(-1), num_samples=1))
    return torch.cat(tokens, dim=1)


def _logits_near(torch, a, b):
    if a.shape != b.shape or a.dtype != b.dtype:
        return False
    af, bf = a.float(), b.float()
    if not (bool(torch.isfinite(af).all()) and bool(torch.isfinite(bf).all())):
        return False
    err = (af - bf).abs().max().item()
    scale = max(bf.abs().max().item(), 1.0)
    rel = ((af - bf).norm() / bf.norm().clamp_min(1e-6)).item()
    return err <= 0.1 * scale and rel <= 0.05


def _op_check(torch, predictor, x):
    """Compare fused operators with the native SDK path for prefill and decode."""
    kw = dict(attention_mask={"full_attention": None}, return_dict=True)
    with torch.no_grad():
        r0 = predictor(inputs_embeds=x, past_key_values=None, use_cache=True, generation_steps=0, **kw)
        with _fast_context(torch, predictor):
            f0 = predictor(inputs_embeds=x, past_key_values=None, use_cache=True, generation_steps=0, **kw)
        if not _logits_near(torch, f0.logits[:, -1], r0.logits[:, -1]):
            raise ValueError("first-step logits drift")
        tok = r0.logits[:, -1].argmax(dim=-1, keepdim=True)
        r1 = predictor(input_ids=tok, past_key_values=r0.past_key_values, use_cache=True, generation_steps=1, **kw)
        with _fast_context(torch, predictor):
            f1 = predictor(input_ids=tok, past_key_values=f0.past_key_values, use_cache=True, generation_steps=1, **kw)
        if not _logits_near(torch, f1.logits[:, -1], r1.logits[:, -1]):
            raise ValueError("decode logits drift")


class _Replay:
    def __init__(self, torch, predictor, x):
        self.x = x.clone()
        stream = torch.cuda.Stream(device=x.device)
        stream.wait_stream(torch.cuda.current_stream())
        with _fast_context(torch, predictor):
            with torch.cuda.stream(stream):
                _frame(torch, predictor, self.x)
                _frame(torch, predictor, self.x)
            stream.synchronize()
            self.graph = torch.cuda.CUDAGraph()
            with torch.cuda.graph(self.graph, stream=stream):
                self.y = _frame(torch, predictor, self.x)

    def __call__(self, x):
        self.x.copy_(x)
        self.graph.replay()
        result = self.y.clone()
        self.x.zero_()
        self.y.zero_()
        return result


def enable(torch, model):
    """Install a guarded per-instance adapter. Never patch global SDK classes."""
    model.voice_cuda_graph = "unsupported"
    size = getattr(model.model, "tts_model_size", None)
    width = _TALKER_WIDTH.get(size)
    if (width is None
            or getattr(model.model, "tts_model_type", None) != "base"
            or torch.__version__ != "2.10.0+cu128"):
        return
    try:
        if (metadata.version("qwen-tts") != "0.1.1"
                or metadata.version("transformers") != "4.57.3"):
            return
    except (metadata.PackageNotFoundError, OSError):
        return
    predictor = model.model.talker.code_predictor
    if (predictor.training or predictor.config._attn_implementation != "sdpa"
            or torch.cuda.device_count() != 1):
        return
    original = predictor.generate
    graph = None
    model.voice_cuda_graph = "pending"

    def disable(exc):
        nonlocal graph
        graph = None
        predictor.generate = original
        model.voice_cuda_graph = "fallback"
        logging.warning("Using native residual prediction (%s)", type(exc).__name__)

    def generate(*args, **kwargs):
        nonlocal graph
        options = kwargs.copy()
        x = options.pop("inputs_embeds", None)
        if (args or options != _OPTIONS or x is None or x.shape != (1, 2, width)
                or x.dtype != torch.bfloat16 or not x.is_cuda or predictor.training):
            model.voice_cuda_graph = "unsupported"
            return original(*args, **kwargs)
        before = torch.cuda.get_rng_state(x.device)
        if graph is None:
            # First real frame: build the graph, check it against the eager
            # operators with the same seed, then use its codes directly.
            try:
                candidate = _Replay(torch, predictor, x)
                torch.cuda.set_rng_state(before, x.device)
                trial = candidate(x)
                trial_rng = torch.cuda.get_rng_state(x.device)
                torch.cuda.set_rng_state(before, x.device)
                with _fast_context(torch, predictor):
                    eager = _frame(torch, predictor, x)
                eager_rng = torch.cuda.get_rng_state(x.device)
                if not torch.equal(trial, eager):
                    raise ValueError("residual codes differ")
                if not torch.equal(trial_rng, eager_rng):
                    raise ValueError("generator state differs")
                _op_check(torch, predictor, x)
                graph = candidate
                model.voice_cuda_graph = "active"
                torch.cuda.set_rng_state(trial_rng, x.device)
                return SimpleNamespace(sequences=trial)
            except Exception as exc:
                disable(exc)
                torch.cuda.set_rng_state(before, x.device)
                return original(*args, **kwargs)
        try:
            tokens = graph(x)
        except RuntimeError as exc:
            # Retry synchronous replay failures once with the native sampler.
            # A broken CUDA context will still surface through TorchSpeech.
            disable(exc)
            torch.cuda.set_rng_state(before, x.device)
            return original(*args, **kwargs)
        model.voice_cuda_graph = "active"
        return SimpleNamespace(sequences=tokens)

    predictor.generate = generate