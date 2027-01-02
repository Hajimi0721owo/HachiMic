"""Guarded single-worker decode for the pinned 0.6B / 1.7B BF16 Windows adapter.

The projection graphs share fixed buffers whose width follows the selected
talker (1024 for 0.6B, 2048 for 1.7B). Speed patch (2026-12-28):
- fused F.rms_norm instead of the SDK's multi-kernel RMSNorm,
- multimodal RoPE prepared once per step instead of once per layer,
- one fixed-capacity cuDNN GQA attention graph with a validity mask instead
  of per-length math-SDPA graphs (saves ~1 GB VRAM and many graph launches).
Prefill, conditioning, sampling, stopping and the cancellation hook stay in Qwen.
"""
import logging


class ReplayError(RuntimeError):
    """Recompute the full segment from its seed with the SDK."""


class ContextLimit(Exception):
    """The SDK can finish this segment without disabling graphs on future jobs."""


class MainReplay:
    capacity = 512

    def __init__(self, torch, core):
        from torch.nn.attention import sdpa_kernel, SDPBackend
        self.sdpa_kernel = sdpa_kernel
        self.SDPBackend = SDPBackend
        self.F = torch.nn.functional
        self.core = core
        self.torch = torch
        self.original = core.forward
        self.blocks = []
        self.step_blocks = []
        self.final_block = None
        self.attentions = {}
        self.attention_graph = None
        self.state = "pending"
        self.validated = False
        self.n = 0

    def _rotate_half(self, x):
        return self.torch.cat((-x[..., x.shape[-1] // 2:], x[..., :x.shape[-1] // 2]), dim=-1)

    @staticmethod
    def _rms_norm(module, hidden):
        # Fused CUDA RMSNorm: same formula as the SDK module, one kernel.
        import torch.nn.functional as F
        return F.rms_norm(hidden, (module.weight.shape[0],), module.weight, module.variance_epsilon)

    def _prepare_rope(self, cos, sin):
        # The SDK repeats this multimodal interleave for every layer of the step.
        # cos/sin depend only on the position ids, so prepare them once and reuse.
        attn = self.core.layers[0].self_attn
        scaling = attn.rope_scaling or {}
        section = scaling["mrope_section"]
        interleaved = scaling.get("interleaved", scaling.get("mrope_interleaved", False))
        if interleaved:
            modality_num = len(section)
            def interleave(x):
                x_t = x[0].clone()
                for i, count in enumerate(section[1:], 1):
                    beg_idx = i
                    end_idx = count * modality_num
                    x_t[..., beg_idx:end_idx:modality_num] = x[beg_idx, ..., beg_idx:end_idx:modality_num]
                return x_t
            dim = cos.shape[-1]
            cos = self.torch.cat([interleave(cos[..., : dim // 2])] * 2, dim=-1)
            sin = self.torch.cat([interleave(sin[..., : dim // 2])] * 2, dim=-1)
        else:
            split = section * 2
            cos = self.torch.cat([m[i % 3] for i, m in enumerate(cos.split(split, dim=-1))], dim=-1)
            sin = self.torch.cat([m[i % 3] for i, m in enumerate(sin.split(split, dim=-1))], dim=-1)
        return cos.unsqueeze(1), sin.unsqueeze(1)

    def _block(self, index):
        # Complete the previous layer, then prepare Q/K/V for the next one.
        if index:
            layer = self.core.layers[index - 1]
            projected = layer.self_attn.o_proj(self.o.transpose(1, 2).reshape(1, 1, -1))
            h = self.x + projected
            h2 = self._rms_norm(layer.post_attention_layernorm, h)
            self.x.copy_(h + layer.mlp(h2))
        else:
            cos, sin = self.core.rotary_emb(self.x, self.ids)
            cos, sin = self._prepare_rope(cos, sin)
            self.cos.copy_(cos)
            self.sin.copy_(sin)
        if index == len(self.core.layers):
            self.out.copy_(self._rms_norm(self.core.norm, self.x))
            return
        layer = self.core.layers[index]
        attn = layer.self_attn
        h = self._rms_norm(layer.input_layernorm, self.x)

        def project(linear):
            return linear(h).view(1, 1, -1, attn.head_dim).transpose(1, 2)

        q = self._rms_norm(attn.q_norm, project(attn.q_proj))
        k = self._rms_norm(attn.k_norm, project(attn.k_proj))
        q = (q * self.cos) + (self._rotate_half(q) * self.sin)
        k = (k * self.cos) + (self._rotate_half(k) * self.sin)
        self.q.copy_(q)
        self.keys[index].index_copy_(2, self.pos, k)
        self.values[index].index_copy_(2, self.pos, project(attn.v_proj))
        self.key_buf.copy_(self.keys[index])
        self.value_buf.copy_(self.values[index])

    def _attention(self):
        # One fixed-capacity cuDNN GQA attention graph for every length.
        # The boolean mask buffer marks the valid prefix; padding is masked out.
        with self.sdpa_kernel([self.SDPBackend.CUDNN_ATTENTION]):
            self.o.copy_(self.F.scaled_dot_product_attention(
                self.q, self.key_buf, self.value_buf,
                attn_mask=self.attn_mask, enable_gqa=True, scale=self.scale,
            ))

    def _capture(self, x):
        t = self.torch
        cfg = self.core.config
        hidden = cfg.hidden_size
        layers = len(self.core.layers)
        self.x = x.new_zeros((1, 1, hidden))
        self.out = t.zeros_like(self.x)
        self.pos = t.zeros(1, device=x.device, dtype=t.long)
        self.ids = t.zeros((3, 1, 1), device=x.device, dtype=t.long)
        cos, sin = self.core.rotary_emb(self.x, self.ids)
        cos, sin = self._prepare_rope(cos, sin)
        self.cos, self.sin = cos.clone(), sin.clone()
        self.scale = self.core.layers[0].self_attn.scaling
        self.q = x.new_zeros((1, cfg.num_attention_heads, 1, cfg.head_dim))
        self.o = t.zeros_like(self.q)
        self.keys = x.new_zeros((layers, 1, cfg.num_key_value_heads, self.capacity, cfg.head_dim))
        self.values = t.zeros_like(self.keys)
        self.key_buf = t.zeros_like(self.keys[0])
        self.value_buf = t.zeros_like(self.values[0])
        self.attn_mask = t.zeros((1, 1, 1, self.capacity), dtype=t.bool, device=x.device)
        self.buffers = (self.x, self.out, self.pos, self.ids, self.cos, self.sin,
                        self.q, self.o, self.keys, self.values, self.key_buf, self.value_buf, self.attn_mask)
        self.stream = t.cuda.Stream(device=x.device)
        self.stream.wait_stream(t.cuda.current_stream())
        self.attn_mask[..., :16] = True
        with t.cuda.stream(self.stream):
            for i in range(layers + 1):
                self._block(i)
            self._attention()
        self.stream.synchronize()
        for i in range(layers + 1):
            graph = t.cuda.CUDAGraph()
            with t.cuda.graph(graph, stream=self.stream):
                self._block(i)
            self.blocks.append(graph)
        graph = t.cuda.CUDAGraph()
        with t.cuda.graph(graph, stream=self.stream):
            self._attention()
        self.attention_graph = graph
        self.attentions[0] = graph
        self.step_blocks = self.blocks[:-1]
        self.final_block = self.blocks[-1]

    def _step(self, x, ids, pos):
        self.x.copy_(x)
        self.ids.copy_(ids)
        self.pos.copy_(pos)
        self.n += 1
        # Extend the mask by one position instead of rewriting the prefix.
        self.attn_mask[..., self.n - 1].fill_(True)
        for block in self.step_blocks:
            block.replay()
            self.attention_graph.replay()
        self.final_block.replay()
        return self.out.clone()

    def _prefill(self, x, mask, result):
        self.n = 0
        n = x.shape[1]
        hidden = self.core.config.hidden_size
        if (x.shape != (1, n, hidden) or not x.is_cuda or x.dtype != self.torch.bfloat16
                or n >= self.capacity or mask is None or mask.shape != (1, n)
                or not bool(mask.eq(1).all()) or result.past_key_values.get_seq_length() != n):
            self.state = "unsupported"
            return
        if not self.blocks:
            self._capture(x)
        cache = result.past_key_values
        if len(cache.layers) != len(self.core.layers):
            raise ReplayError("Unexpected KV layer count")
        for i, layer in enumerate(cache.layers):
            self.keys[i, :, :, :n].copy_(layer.keys)
            self.values[i, :, :, :n].copy_(layer.values)
        self.n = n
        # Seed the mask with the prefill prefix; each decode step extends it.
        self.attn_mask.zero_()
        self.attn_mask[..., :n].fill_(True)

    def _forward(self, *args, **kw):
        from transformers.modeling_outputs import BaseModelOutputWithPast
        x = kw.get("inputs_embeds")
        if x is None or x.shape[1] != 1 or not self.n:
            result = self.original(*args, **kw)
            if x is not None and x.shape[1] > 1:
                try:
                    self._prefill(x, kw.get("attention_mask"), result)
                except ReplayError:
                    raise
                except (ValueError, TypeError, AttributeError, IndexError, KeyError, RuntimeError) as error:
                    raise ReplayError("Prefill failed") from error
            return result
        if self.n >= self.capacity:
            raise ContextLimit
        try:
            mask = kw["attention_mask"]
            if (mask.shape != (1, self.n + 1)
                    or x.shape != (1, 1, self.core.config.hidden_size)
                    or kw["cache_position"].numel() != 1):
                raise ReplayError("Unsupported context")
            z = self._step(x, kw["position_ids"], kw["cache_position"])
            if not self.validated:
                reference = self.original(*args, **kw)
                t = self.torch

                def near(a, b):
                    if a.shape != b.shape or a.dtype != b.dtype:
                        return False
                    af = a.float()
                    bf = b.float()
                    if not bool(t.isfinite(af).all()) or not bool(t.isfinite(bf).all()):
                        return False
                    err = (af - bf).abs().max().item()
                    scale = max(bf.abs().max().item(), 1e-3)
                    rel = ((af - bf).norm() / bf.norm().clamp_min(1e-6)).item()
                    return err <= 0.05 * scale + 0.01 and rel <= 0.02

                ok = near(z, reference.last_hidden_state)
                if ok:
                    for i, layer in enumerate(reference.past_key_values.layers):
                        if not (near(self.keys[i, :, :, :self.n], layer.keys)
                                and near(self.values[i, :, :, :self.n], layer.values)):
                            ok = False
                            break
                if not ok:
                    raise ReplayError("First step mismatch")
                self.validated = True
                self.state = "active"
                # Return the replay hidden state so the first (cold) step feeds
                # the same tensor as later jobs; cache was already advanced by
                # the reference call above.
            else:
                self.state = "active"
            # The adapter alone owns incremental KV. The pinned Qwen wrapper
            # consumes only hidden_states[-1] and supplies explicit positions.
            return BaseModelOutputWithPast(last_hidden_state=z,
                                           past_key_values=kw["past_key_values"], hidden_states=(z,))
        except ReplayError:
            raise
        except (KeyError, ValueError, TypeError, AttributeError, IndexError, RuntimeError) as error:
            raise ReplayError("Decode failed") from error

    def clear(self):
        self.n = 0
        with self.torch.inference_mode():
            for value in getattr(self, "buffers", ()):
                value.zero_()

    def generate(self, call):
        if self.state == "fallback":
            return call()
        # Only the Studio worker owns this model instance. No SDK class patches.
        self.core.forward = self._forward
        try:
            return call()
        except ContextLimit:
            self.state = "unsupported"
            logging.info("Retrying long segment with dynamic SDK cache")
        except ReplayError:
            self.state = "fallback"
            logging.warning("Main graph unavailable, retrying entire segment with SDK")
        finally:
            self.core.forward = self.original
            self.clear()
        if self.state == "fallback":
            self.blocks.clear()
            self.step_blocks = []
            self.final_block = None
            self.attentions.clear()
            self.attention_graph = None
            self.buffers = ()
            self.keys = self.values = self.key_buf = self.value_buf = None
        return call()


def build(torch, model):
    widths = {"0b6": 1024, "1b7": 2048}
    size = getattr(model.model, "tts_model_size", None)
    if (getattr(model, "voice_cuda_graph", None) != "pending" or size not in widths
            or torch.cuda.get_device_capability() not in ((8, 6), (12, 0))):
        return None
    core = model.model.talker.model
    cfg = core.config
    if (core.training or cfg._attn_implementation != "sdpa" or cfg.sliding_window is not None
            or cfg.hidden_size != widths[size]
            or (len(core.layers), cfg.num_attention_heads, cfg.num_key_value_heads,
                cfg.head_dim) != (28, 16, 8, 128)):
        return None
    return MainReplay(torch, core)
