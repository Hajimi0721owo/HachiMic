"""No network, CUDA runtime, or voice data required."""
from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from studio import cuda_predictor as fast


class PredictorTests(TestCase):
    def setUp(self):
        self.torch = Mock(__version__="2.10.0+cu128", bfloat16="bf16")
        self.torch.equal.side_effect = lambda a, b: a == b
        self.torch.cuda.device_count.return_value = 1
        self.torch.cuda.get_rng_state.side_effect = ["before", "after", "after", "next", "last"]
        self.x = NS(shape=(1, 2, 1024), dtype="bf16", device="cuda:0", is_cuda=True)
        self.original = Mock(return_value=NS(sequences="reference"))
        self.predictor = NS(generate=self.original, training=False,
                            config=NS(_attn_implementation="sdpa"))
        self.sdk = NS(model=NS(tts_model_size="0b6", tts_model_type="base",
                               talker=NS(code_predictor=self.predictor)))
        versions = {"qwen-tts": "0.1.1", "transformers": "4.57.3"}
        self.version = patch.object(fast.metadata, "version", side_effect=versions.get)
        self.version.start()
        self.addCleanup(self.version.stop)
        self.options = dict(fast._OPTIONS, inputs_embeds=self.x)
        self.fast_context = patch.object(fast, "_fast_context", side_effect=lambda *a, **k: nullcontext())
        self.fast_context.start()
        self.addCleanup(self.fast_context.stop)

    def test_preserves_original_for_unknown_models_and_options(self):
        self.sdk.model.tts_model_size = "other"
        fast.enable(self.torch, self.sdk)
        self.assertIs(self.predictor.generate, self.original)
        self.sdk.model.tts_model_size = "0b6"
        fast.enable(self.torch, self.sdk)
        with patch.object(fast, "_Replay") as make:
            self.predictor.generate(**dict(self.options, top_p=0.7))
            self.predictor.generate(**dict(self.options, max_new_tokens=12))
            self.predictor.generate(**dict(self.options, inputs_embeds=None))
            make.assert_not_called()
        self.assertEqual(self.original.call_count, 3)

    def test_1b7_uses_its_own_width(self):
        self.sdk.model.tts_model_size = "1b7"
        fast.enable(self.torch, self.sdk)
        self.assertEqual(self.sdk.voice_cuda_graph, "pending")
        self.predictor.generate(**self.options)
        self.assertEqual(self.sdk.voice_cuda_graph, "unsupported")
        wide = NS(shape=(1, 2, 2048), dtype="bf16", device="cuda:0", is_cuda=True)
        with patch.object(fast, "_Replay") as make, patch.object(fast, "_frame", return_value="codes"), \
                patch.object(fast, "_op_check") as op_check:
            make.return_value.side_effect = ["codes"]
            result = self.predictor.generate(**dict(self.options, inputs_embeds=wide))
            self.assertEqual(result.sequences, "codes")
            make.assert_called_once()
            op_check.assert_called_once()

    def test_different_runtime_or_multiple_devices_keep_native(self):
        self.torch.__version__ = "different"
        fast.enable(self.torch, self.sdk)
        self.assertIs(self.predictor.generate, self.original)
        self.torch.__version__ = "2.10.0+cu128"
        self.torch.cuda.device_count.return_value = 2
        fast.enable(self.torch, self.sdk)
        self.assertIs(self.predictor.generate, self.original)
        self.assertEqual(self.sdk.voice_cuda_graph, "unsupported")

    def test_capture_once_validates_and_returns_graph_codes(self):
        fast.enable(self.torch, self.sdk)
        with patch.object(fast, "_Replay") as make, patch.object(fast, "_frame", return_value="first"), \
                patch.object(fast, "_op_check") as op_check:
            make.return_value.side_effect = ["first", "second", "third"]
            for answer in ("first", "second", "third"):
                self.assertEqual(self.predictor.generate(**self.options).sequences, answer)
            make.assert_called_once()
            op_check.assert_called_once()
        self.original.assert_not_called()
        self.torch.cuda.set_rng_state.assert_called_with("after", "cuda:0")
        self.assertEqual(self.sdk.voice_cuda_graph, "active")

    def check_fallback(self, result):
        fast.enable(self.torch, self.sdk)
        with patch.object(fast, "_Replay") as make, patch.object(fast, "_frame", return_value="reference"), \
                patch.object(fast, "_op_check"), self.assertLogs(level="WARNING"):
            make.return_value.side_effect = [result]
            self.assertIs(self.predictor.generate(**self.options), self.original.return_value)
        self.assertIs(self.predictor.generate, self.original)
        self.torch.cuda.set_rng_state.assert_called_with("before", "cuda:0")

    def test_bad_codes_disable_optimization(self):
        self.check_fallback("different")

    def test_bad_rng_disable_optimization(self):
        self.torch.cuda.get_rng_state.side_effect = ["before", "after", "divergent"]
        self.check_fallback("reference")

    def test_logit_drift_disables_optimization(self):
        fast.enable(self.torch, self.sdk)
        with patch.object(fast, "_Replay") as make, patch.object(fast, "_frame", return_value="reference"), \
                patch.object(fast, "_op_check", side_effect=ValueError("first-step logits drift")), \
                self.assertLogs(level="WARNING"):
            make.return_value.side_effect = ["reference"]
            self.assertIs(self.predictor.generate(**self.options), self.original.return_value)
        self.assertIs(self.predictor.generate, self.original)
        self.torch.cuda.set_rng_state.assert_called_with("before", "cuda:0")

    def test_capture_failure_keeps_native_result(self):
        self.check_fallback(RuntimeError("device unavailable"))

    def test_replay_failure_restores_frame_rng_and_uses_native(self):
        fast.enable(self.torch, self.sdk)
        with patch.object(fast, "_Replay") as make, patch.object(fast, "_frame", return_value="reference"), \
                patch.object(fast, "_op_check"), self.assertLogs(level="WARNING"):
            make.return_value.side_effect = ["reference", RuntimeError("replay failed")]
            self.predictor.generate(**self.options)
            self.assertEqual(self.sdk.voice_cuda_graph, "active")
            self.assertIs(self.predictor.generate(**self.options), self.original.return_value)
        self.torch.cuda.set_rng_state.assert_called_with("next", "cuda:0")
        self.assertIs(self.predictor.generate, self.original)
        self.assertEqual(self.sdk.voice_cuda_graph, "fallback")