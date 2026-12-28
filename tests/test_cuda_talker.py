"""CPU tests for the guarded adapter and retry lifecycle."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from studio import cuda_talker as fast


class FakeState:
    shape = (1, 1, 1024)
    dtype = "bf16"

    def float(self):
        return self

    def __sub__(self, other):
        return self

    def abs(self):
        return self

    def max(self):
        return self

    def item(self):
        return 0.0

    def norm(self):
        return self

    def clamp_min(self, other):
        return self

    def __truediv__(self, other):
        return self

    def __le__(self, other):
        return True


class TestMainReplay(TestCase):
    def adapter(self):
        graph = fast.MainReplay.__new__(fast.MainReplay)
        graph.original = Mock()
        graph.core = SimpleNamespace(forward=graph.original)
        graph.state = 'pending'
        graph.blocks, graph.attentions = [object()], {1: object()}
        graph.clear = Mock()
        return graph

    def test_guard_rejects_other_predictors_or_hardware(self):
        torch = Mock()
        sdk = SimpleNamespace(voice_cuda_graph='unsupported',
                              model=SimpleNamespace(tts_model_type='base', tts_model_size='other'))
        self.assertIsNone(fast.build(torch, sdk))
        sdk.voice_cuda_graph = 'pending'
        sdk.model.tts_model_size = '0b6'
        torch.cuda.get_device_capability.return_value = (8, 9)
        self.assertIsNone(fast.build(torch, sdk))

    def test_first_validated_step_returns_replay_hidden_state(self):
        try:
            from transformers.modeling_outputs import BaseModelOutputWithPast
        except ImportError:
            self.skipTest("transformers not installed")
        adapter = self.adapter()
        adapter.validated = False
        adapter.n = 1
        adapter.capacity = 512
        adapter.torch = Mock()
        adapter.core = SimpleNamespace(forward=adapter.original,
                                       config=SimpleNamespace(hidden_size=1024))
        adapter._step = Mock(return_value=FakeState())
        cache = SimpleNamespace(layers=[])
        mask = Mock()
        mask.shape = (1, 2)
        x = Mock()
        x.shape = (1, 1, 1024)
        pos = Mock()
        pos.numel.return_value = 1
        adapter.original.return_value = SimpleNamespace(last_hidden_state=FakeState(),
                                                        past_key_values=SimpleNamespace(layers=[]))
        result = adapter._forward(inputs_embeds=x, attention_mask=mask,
                                  position_ids=Mock(), cache_position=pos,
                                  past_key_values=cache)
        self.assertIsInstance(result, BaseModelOutputWithPast)
        self.assertIs(result.last_hidden_state, adapter._step.return_value)
        self.assertIs(result.past_key_values, cache)
        self.assertTrue(adapter.validated)
        self.assertEqual(adapter.state, "active")

    def test_success_restores_the_sdk(self):
        adapter = self.adapter()
        def call():
            self.assertEqual(adapter.core.forward, adapter._forward)
            return 'wave'
        self.assertEqual(adapter.generate(call), 'wave')
        self.assertIs(adapter.core.forward, adapter.original)
        adapter.clear.assert_called_once()

    def test_interruption_does_not_retry(self):
        adapter = self.adapter()
        call = Mock(side_effect=InterruptedError)
        with self.assertRaises(InterruptedError):
            adapter.generate(call)
        call.assert_called_once()
        self.assertIs(adapter.core.forward, adapter.original)
        adapter.clear.assert_called_once()

    def test_long_context_retries_one_segment_and_keeps_graphs(self):
        adapter = self.adapter()
        call = Mock(side_effect=[fast.ContextLimit(), 'dynamic'])
        self.assertEqual(adapter.generate(call), 'dynamic')
        self.assertEqual(adapter.state, 'unsupported')
        self.assertTrue(adapter.blocks and adapter.attentions)
        self.assertIs(adapter.core.forward, adapter.original)
        self.assertEqual(adapter.generate(lambda: adapter.core.forward), adapter._forward)
        self.assertIs(adapter.core.forward, adapter.original)

    def test_failure_retries_once_and_stays_disabled(self):
        adapter = self.adapter()
        call = Mock(side_effect=[fast.ReplayError(), 'native'])
        with self.assertLogs(level='WARNING'):
            self.assertEqual(adapter.generate(call), 'native')
        self.assertEqual(call.call_count, 2)
        self.assertEqual(adapter.state, 'fallback')
        self.assertFalse(adapter.attentions or adapter.blocks)
        self.assertIs(adapter.core.forward, adapter.original)
        self.assertEqual(adapter.generate(lambda: adapter.core.forward), adapter.original)

    def test_unrelated_runtime_errors_propagate(self):
        adapter = self.adapter()
        call = Mock(side_effect=RuntimeError)
        with self.assertRaises(RuntimeError):
            adapter.generate(call)
        call.assert_called_once()
        self.assertIs(adapter.core.forward, adapter.original)