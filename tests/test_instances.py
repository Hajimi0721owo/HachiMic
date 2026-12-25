"""Only ephemeral loopback sockets, a mock studio and disposable control files."""
from contextlib import ExitStack
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock, patch

from studio import client, server
from studio.settings import StudioError


class InstanceChecks(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(TemporaryDirectory()))
        self.other = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(server, "PORT", 0))
        stack.enter_context(patch.object(server, "HOME", self.home))
        stack.enter_context(patch.object(client, "HOME", self.home))
        self.process = stack.enter_context(patch.object(client.subprocess, "Popen"))
        self.http = stack.enter_context(server.LocalServer())
        self.http.studio = Mock()
        self.http.studio.status.return_value = {"app": "voice-studio"}
        self.http.studio.act.return_value = {"ok": True}
        self.control = self.home / "control"
        self.control.write_text(self.http.token, encoding="ascii")
        port = self.http.server_port
        stack.enter_context(patch.object(server, "ADDRESS", f"127.0.0.1:{port}"))
        stack.enter_context(patch.object(client, "PORT", port))
        thread = Thread(target=self.http.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        stack.callback(thread.join, 2)
        stack.callback(self.http.shutdown)

    def test_own_instance_reused_without_proxy_or_new_process(self):
        with patch("urllib.request.getproxies", side_effect=AssertionError):
            self.assertEqual(client.start(), {"app": "voice-studio"})
            self.assertTrue(client.request("reply", {"text": "test"})["ok"])
        self.process.assert_not_called()
        self.http.studio.act.assert_called_once_with("reply", {"text": "test"})

    def test_other_home_even_with_copied_marker_and_same_port(self):
        with patch.object(client, "HOME", self.other):
            for marker in (None, secrets.token_hex(32), self.http.token):
                if marker:
                    (self.other / "control").write_text(marker, encoding="ascii")
                with self.assertRaisesRegex(StudioError, "VOICE_PORT"):
                    client.start()
                with self.assertRaises(StudioError):
                    client.request("render", {"text": "test"})
                with self.assertRaises(StudioError):
                    client.stop()
        self.process.assert_not_called()
        self.http.studio.status.assert_not_called()
        self.http.studio.act.assert_not_called()
        self.assertTrue(client.start())

    def test_unknown_legacy_redirect_and_swapped_service_only_see_probe(self):
        self.assertTrue(client.start())
        seen = []

        def legacy(handler):
            seen.append((handler.path, "X-Voice-Control" in handler.headers,
                         handler.headers.get("Content-Length")))
            if len(seen) == 1:
                return handler.send_data({"app": "voice-studio"})
            handler.send_response(302)
            handler.send_header("Location", "/api/status")
            handler.end_headers()

        with patch.object(server.Handler, "fetch", legacy):
            for route in ("reply", "shutdown", "transcribe"):
                with self.assertRaises(StudioError):
                    client.request(route, {"text": "test"})
        self.assertEqual(seen, [("/api/instance", False, None)] * 3)
        self.http.studio.act.assert_not_called()

    def test_unresponsive_or_stale_marker_is_never_removed(self):
        for error in (TimeoutError, ConnectionRefusedError):
            with patch.object(client.HTTPConnection, "connect", side_effect=error):
                with self.assertRaisesRegex(StudioError, "异常退出"):
                    client.start()
            self.assertTrue(self.control.exists())
            self.process.assert_not_called()

    def test_slow_initialization_waits_until_listen_then_authenticates(self):
        # Simulate a slow Windows model check, with a reserved but not yet listening socket.
        with server.LocalServer(defer_listen=True) as pending, ExitStack() as stack:
            port = pending.server_port
            stack.enter_context(patch.object(client, "PORT", port))
            stack.enter_context(patch.object(server, "ADDRESS", f"127.0.0.1:{port}"))
            stack.enter_context(patch.object(client, "WINDOWS", True))
            connect = client.HTTPConnection.connect
            self.control.unlink()  # Disposable fixture only.
            stack.enter_context(patch.object(client, "runtime_path", return_value=Path(__file__)))
            clock = stack.enter_context(patch.object(client, "time"))
            clock.monotonic.return_value = 0
            self.process.return_value.poll.return_value = None

            def tick(_):
                clock.monotonic.return_value += 3
                if clock.monotonic.return_value == 3:
                    self.control.write_text(pending.token, encoding="ascii")
                if clock.monotonic.return_value == 9:
                    pending.studio = self.http.studio
                    pending.server_activate()
                    thread = Thread(target=pending.serve_forever, args=(0.01,), daemon=True)
                    thread.start()
                    stack.callback(thread.join, 2)
                    stack.callback(pending.shutdown)

            clock.sleep.side_effect = tick

            def start_connect(connection):
                if clock.monotonic.return_value == 0:
                    raise ConnectionRefusedError
                if not hasattr(pending, "studio"):
                    raise TimeoutError
                connect(connection)

            stack.enter_context(patch.object(client.HTTPConnection, "connect", start_connect))
            with patch.object(client.subprocess, "CREATE_NO_WINDOW", 1, create=True), \
                    patch.object(client.subprocess, "CREATE_NEW_PROCESS_GROUP", 2, create=True):
                self.assertEqual(client.start(), {"app": "voice-studio"})
            self.process.assert_called_once()
            self.assertGreater(clock.monotonic(), 4)

    def test_windows_console_close_triggers_shutdown_and_cleans_marker(self):
        registered = []
        removed = []

        class FakeKernel32:
            def SetConsoleCtrlHandler(self, callback, add):
                if add:
                    registered.append(callback)
                else:
                    removed.append(callback)
                return 1

        fake_windll = Mock(kernel32=FakeKernel32())
        with ExitStack() as stack:
            home = Path(stack.enter_context(TemporaryDirectory()))
            token_path = home / "control"
            stack.enter_context(patch.object(server, "HOME", home))
            stack.enter_context(patch.object(server, "TOKEN", token_path))
            stack.enter_context(patch.object(server, "PORT", 0))
            stack.enter_context(patch.object(server, "WINDOWS", True))
            stack.enter_context(patch.object(server, "Studio", return_value=Mock()))
            stack.enter_context(patch.object(server.signal, "signal"))
            stack.enter_context(patch.object(server.ctypes, "WINFUNCTYPE", lambda *_: (lambda fn: fn), create=True))
            stack.enter_context(patch.object(server.ctypes, "windll", fake_windll, create=True))

            runner = Thread(target=server.run, daemon=True)
            runner.start()
            for _ in range(100):
                if registered and token_path.is_file():
                    break
                server.time.sleep(0.02)
            self.assertEqual(len(registered), 1)
            self.assertTrue(token_path.is_file())
            self.assertFalse(registered[0](0))   # CTRL_C_EVENT passes through to Python
            self.assertFalse(registered[0](1))   # CTRL_BREAK_EVENT passes through to Python
            self.assertFalse(registered[0](99))
            self.assertTrue(registered[0](2))  # CTRL_CLOSE_EVENT
            runner.join(3)
            self.assertFalse(runner.is_alive())
            self.assertFalse(token_path.exists())
            self.assertEqual(len(removed), 1)

    def test_windows_console_close_during_init_preserves_ctrl_c_and_cleans_marker(self):
        registered = []
        removed = []
        init_started = server.threading.Event()
        init_interrupted = server.threading.Event()

        class FakeKernel32:
            def SetConsoleCtrlHandler(self, callback, add):
                if add:
                    registered.append(callback)
                else:
                    removed.append(callback)
                return 1

        def slow_studio():
            init_started.set()
            init_interrupted.wait(3)
            raise KeyboardInterrupt

        fake_windll = Mock(kernel32=FakeKernel32())
        with ExitStack() as stack:
            home = Path(stack.enter_context(TemporaryDirectory()))
            token_path = home / "control"
            stack.enter_context(patch.object(server, "HOME", home))
            stack.enter_context(patch.object(server, "TOKEN", token_path))
            stack.enter_context(patch.object(server, "PORT", 0))
            stack.enter_context(patch.object(server, "WINDOWS", True))
            stack.enter_context(patch.object(server, "Studio", side_effect=slow_studio))
            stack.enter_context(patch.object(server.signal, "signal"))
            stack.enter_context(patch.object(server._thread, "interrupt_main", side_effect=init_interrupted.set))
            stack.enter_context(patch.object(server.ctypes, "WINFUNCTYPE", lambda *_: (lambda fn: fn), create=True))
            stack.enter_context(patch.object(server.ctypes, "windll", fake_windll, create=True))

            runner = Thread(target=server.run, daemon=True)
            runner.start()
            self.assertTrue(init_started.wait(2))
            self.assertEqual(len(registered), 1)
            self.assertTrue(token_path.is_file())
            self.assertFalse(registered[0](0))  # CTRL_C_EVENT is never swallowed during init
            self.assertTrue(registered[0](2))   # CTRL_CLOSE_EVENT interrupts init and cleans marker
            runner.join(3)
            self.assertFalse(runner.is_alive())
            self.assertFalse(token_path.exists())
            self.assertEqual(len(removed), 1)
