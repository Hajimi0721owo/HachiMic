"""CPU tests for the guarded adapter and retry lifecycle."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from studio import cuda_talker as fast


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
        sdk = SimpleNamespace(voice_cuda_graph='unsupported')
        self.assertIsNone(fast.build(torch, sdk))
        sdk.voice_cuda_graph = 'pending'
        torch.cuda.get_device_capability.return_value = (8, 9)
        self.assertIsNone(fast.build(torch, sdk))

    def test_build_accepts_1b7_on_sm120_and_limits_attention_graphs(self):
        torch = Mock()
        torch.cuda.get_device_capability.return_value = (12, 0)
        cfg = SimpleNamespace(
            _attn_implementation='sdpa',
            sliding_window=None,
            hidden_size=2048,
            num_attention_heads=16,
            num_key_value_heads=8,
            head_dim=128,
        )
        core = SimpleNamespace(training=False, config=cfg, layers=[object()] * 28, forward=Mock())
        sdk = SimpleNamespace(
            voice_cuda_graph='pending',
            model=SimpleNamespace(talker=SimpleNamespace(model=core)),
        )
        replay = fast.build(torch, sdk)
        self.assertIsNotNone(replay)
        self.assertEqual(replay.hidden_size, 2048)
        self.assertEqual(replay.attention_limit, 32)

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
