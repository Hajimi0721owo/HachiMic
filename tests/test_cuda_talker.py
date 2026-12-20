"""CPU tests for the guarded adapter, retry lifecycle and loopback-only client."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.request import HTTPSHandler, ProxyHandler

from studio import cuda_talker as fast, client
from studio.settings import StudioError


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

    def test_loopback_client_no_proxy_https_or_redirect(self):
        with patch('urllib.request.getproxies', side_effect=AssertionError):
            opener = client.local_opener()
        self.assertFalse(any(isinstance(h, (HTTPSHandler, ProxyHandler)) for h in opener.handlers))
        handler = next(h for h in opener.handlers if isinstance(h, client.LocalOnly))
        with self.assertRaises(StudioError):
            handler.redirect_request(None, None, 302, '', {}, 'http://127.0.0.1/')
        self.assertEqual(set(opener.handle_open), {'http', 'unknown'})
