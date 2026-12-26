"""Synthetic Stop payloads and in-process dispatch. No network, model or audio device."""
from contextlib import ExitStack, redirect_stdout
import io
import json
import os
from unittest import TestCase
from unittest.mock import ANY, Mock, patch

from examples import codex_voice as voice
from studio import client, reader_stream, reading, server, service
from studio.renders import Job
from studio.settings import RATE, StudioError

TEXT = "如果已经备份，可以继续。否则请先停止。"


class ReaderChecks(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.studio = service.Studio.__new__(service.Studio)
        self.studio.reader = reading.Reader()
        self.studio.preset_source = "bundled"
        self.studio.renders = Mock(folder=True)
        self.studio.renders.recognition.folder = None
        self.job = Job("kimi", TEXT, 1, 13, transient=True)
        self.studio.renders.submit.return_value = self.job
        self.request = stack.enter_context(patch.object(client, "request", side_effect=self.studio.act))
        self.sink = Mock(started=False)
        self.sink.queued.return_value = 0
        self.player = stack.enter_context(patch.object(reader_stream, "open_output", return_value=self.sink))
        self.output = stack.enter_context(redirect_stdout(io.StringIO()))
        self.event = dict(hook_event_name="Stop", stop_hook_active=False, session_id="session-a",
                          turn_id="turn-a", cwd=os.getcwd(), last_assistant_message="朗读：" + TEXT)
        self.scope = voice.scope_for("session-a")

    def emit(self, **changes):
        data = json.dumps(dict(self.event, **changes)).encode()
        voice.forward(io.BytesIO(data))

    def open(self):
        self.owner = self.request("reading", dict(op="open", scope=self.scope))["owner"]

    def finish(self, **overrides):
        self.job.state = "done"
        self.job.result = dict(id=self.job.id, duration=1, temporary=True, text=TEXT,
                               warnings=[], voice="kimi")
        self.job.result.update(overrides)

    def test_end_to_end_checked_original_in_memory_and_exit(self):
        pcm = b"\x00\x12" * RATE
        self.finish()
        self.job.audio.extend(pcm)

        def tick(_):
            if self.sink.close.called:
                raise KeyboardInterrupt
            if not self.studio.reader.job:
                self.emit(transcript_path="/never/open/this")

        with patch.object(voice.time, "sleep", tick), patch.object(client, "audio") as fetch, \
                patch("tempfile.TemporaryDirectory", side_effect=AssertionError), \
                patch("subprocess.Popen", side_effect=AssertionError), self.assertRaises(KeyboardInterrupt):
            voice.listen(self.scope)
        self.studio.renders.submit.assert_called_once_with(
            dict(text=TEXT, voice="kimi", temporary=True), reader=ANY)
        fetch.assert_not_called()
        self.assertEqual(b"".join(call.args[0] for call in self.sink.write.call_args_list), pcm)
        self.sink.close.assert_called_once_with(True)
        self.assertNotIn(TEXT, self.output.getvalue())
        self.assertIsNone(self.studio.reader.owner)
        self.assertFalse(self.job.audio or self.job.result or self.job.text)

    def test_closed_other_session_or_directory_never_sends_text(self):
        self.emit()
        self.open()
        self.emit(session_id="session-b")
        self.emit(cwd=os.getcwd() + "/child")
        self.assertNotIn(TEXT, str(self.request.call_args_list))
        self.studio.renders.submit.assert_not_called()
        with self.assertRaises(StudioError):
            self.open()

    def test_only_whole_explicit_final_messages(self):
        for detail in (dict(hook_event_name="PreToolUse"), dict(stop_hook_active=True),
                       dict(stop_hook_active=None), dict(error="error"), dict(agent_id="child"),
                       dict(turn_id=None), dict(last_assistant_message=TEXT)):
            self.emit(**detail)
        for text in ("", "未完成", "好。" * 121, TEXT + "\n例外。", TEXT + "邮箱是示例。",
                     TEXT + "需要查看 /tmp 文件。", "密码是春天。", "x" * 32 + "。", "联系123456。",
                     "请看 example.test。", "请看\u202e结果。", "这是代码 {return}。", "助记词保密。"):
            self.emit(last_assistant_message="朗读：" + text)
        self.request.assert_not_called()

    def test_invalid_input_and_failed_requests_are_quiet(self):
        self.request.side_effect = RuntimeError(TEXT)
        for payload in (b"{", b'{"cwd":"a","cwd":"b"}', b"x" * 65537, json.dumps(self.event).encode()):
            with patch.object(voice.sys, "stdin", Mock(buffer=io.BytesIO(payload))):
                voice.hook()
        self.assertEqual(self.output.getvalue(), "{}\n" * 4)
        self.player.assert_not_called()

    def test_control_header_and_preset_required(self):
        handler = Mock(headers={})
        handler.server.token = "test"
        server.Handler.post(handler, "reading", {"op": "open"})
        handler.send_error.assert_called_once_with(403)
        handler.server.studio.act.assert_not_called()
        self.studio.preset_source = "external"
        with self.assertRaises(StudioError):
            self.open()

    def test_invalid_grant_and_sensitive_payload_rejected_on_server(self):
        self.open()
        target = dict(scope=self.scope, turn=voice.fingerprint("a"))
        grant = self.request("reading", dict(op="check", **target))["grant"]
        self.request("reading", dict(op="offer", grant="other", text=TEXT, **target))
        self.request("reading", dict(op="offer", grant=grant, text="这是验证码。", **target))
        self.studio.renders.submit.assert_not_called()

    def test_busy_and_repeated_turns_are_not_queued(self):
        self.open()
        self.emit()
        self.assertIsNone(voice.current(self.owner)["job"])
        self.emit(turn_id="busy")
        self.finish()
        self.assertEqual(voice.current(self.owner)["job"], self.job.id)
        self.request("reading", dict(op="done", owner=self.owner, id=self.job.id))
        self.emit()
        self.emit(turn_id="busy")
        self.studio.renders.submit.assert_called_once()

    def test_expiry_cancel_and_old_grant(self):
        for delta in (reading.HEARTBEAT, reading.TTL):
            self.job.cancel.clear()
            self.open()
            self.emit()
            reader = self.studio.reader
            grant = reader.grant
            with patch.object(reading.time, "monotonic", return_value=reader.pulse + delta):
                if delta == reading.TTL:
                    reader.pulse += delta
                reader.expire()
                self.assertTrue(self.job.cancel.is_set())
                self.assertIsNone(reader.owner)
            self.open()
            self.request("reading", dict(op="offer", scope=self.scope, turn=voice.fingerprint("t"),
                                         grant=grant, text=TEXT))
            self.assertIsNone(reader.job)
            self.request("reading", dict(op="close", owner=self.owner))

    def test_asr_missing_condition_warnings_and_failure_do_not_play(self):
        for state, changes in [("done", dict(heard="可以继续。")), ("done", dict(heard=None)),
                               ("done", dict(warnings=["请核对读音"])), ("failed", {})]:
            self.job.cancel.clear()
            self.open()
            self.emit()
            self.finish(**changes)
            self.job.state = state
            self.studio.renders.recognition.folder = True
            with self.assertRaises(RuntimeError):
                voice.current(self.owner)
        self.player.assert_not_called()

    def test_invalid_original_or_interrupted_output(self):
        self.open()
        self.emit()
        self.finish()
        self.job.audio.extend(b"\x00\x12" * RATE)
        with self.assertRaises(ValueError):
            voice.play_checked(self.owner, self.job.id, 0.5)
        self.player.assert_not_called()
        with patch.object(voice.time, "sleep", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            voice.play_checked(self.owner, self.job.id, 1)
        self.sink.close.assert_called_once_with(False)
        self.sink.write.assert_called_once()

    def test_revoked_while_opening_never_submits(self):
        self.open()
        self.emit()
        self.finish()
        self.job.audio.extend(b"\x00\x12" * RATE)

        def revoke():
            self.request("reading", dict(op="close", owner=self.owner))
            return self.sink

        self.player.side_effect = revoke
        with self.assertRaises(RuntimeError):
            voice.play_checked(self.owner, self.job.id, 1)
        self.sink.write.assert_not_called()
        self.sink.close.assert_called_once_with(False)

    def test_checked_job_rejects_preview_and_missing_output(self):
        self.open()
        self.emit()
        self.finish()
        self.job.audio.extend(b"\x00\x12" * RATE)
        with patch.object(client, "request", return_value=dict(
                active=True, id=self.job.id, original=False, complete=True, eof=True,
                offset=0, pcm="AAE=")), self.assertRaises(ValueError):
            voice.play_checked(self.owner, self.job.id, 1)
        self.player.assert_not_called()
        self.player.side_effect = OSError("unavailable")
        with self.assertRaises(RuntimeError):
            voice.play_checked(self.owner, self.job.id, 1)
        self.sink.write.assert_not_called()

    def test_decline_or_noninteractive_never_arms(self):
        with patch.object(voice.sys, "argv", ["reader", "listen"]), \
                patch.object(voice.sys, "stdin", Mock(isatty=lambda: False)), self.assertRaises(SystemExit):
            voice.main()
        with patch.object(voice.sys, "argv", ["reader", "listen"]), \
                patch.object(voice.sys, "stdin", Mock(isatty=lambda: True)), \
                patch.object(voice.sys.stdout, "isatty", return_value=True), \
                patch.object(voice.getpass, "getpass", return_value="session-a"), \
                patch.object(voice.signal, "signal"), patch("builtins.input", return_value="no"):
            voice.main()
        self.request.assert_not_called()

    def test_actual_render_queue_with_synthetic_pcm_never_archives(self):
        archive = Mock()
        archive.read.side_effect = StudioError("temporary")
        self.studio.archive = archive
        library = Mock()
        library.get.return_value = Mock(temporary=False)
        asr = Mock(folder=True)
        asr.hear.return_value = TEXT
        with patch("studio.renders.threading.Thread.start"):
            renders = service.Renders("mock", library, archive, asr)
        self.studio.renders = renders
        renders.engine = Mock()
        pcm = b"\x00\x12" * RATE
        renders.engine.stream.return_value = (block for block in [pcm])
        self.open()
        self.emit()
        job = renders.pending.get_nowait()
        renders._render(job)
        self.assertTrue(job.transient)
        self.assertEqual(job.text, TEXT)
        self.assertEqual(renders.engine.stream.call_args.args[0], TEXT)
        self.assertEqual(voice.current(self.owner)["job"], job.id)
        with patch.object(voice.time, "sleep"):
            voice.play_checked(self.owner, job.id, 1)
        self.assertEqual(b"".join(call.args[0] for call in self.sink.write.call_args_list), pcm)
        asr.hear.assert_called_once_with(pcm, temporary=True)
        archive.save.assert_not_called()

    def test_lost_grant_before_playback_and_stale_render(self):
        self.open()
        self.emit()
        self.finish()
        self.job.created -= reading.JOB_LIMIT
        with self.assertRaises(RuntimeError):
            voice.play_checked(self.owner, self.job.id, 1)
        self.player.assert_not_called()
        self.assertTrue(self.job.cancel.is_set())


class TransportChecks(TestCase):
    def test_reading_requires_instance_proof_before_control_or_payload(self):
        with patch.object(client, "HTTPConnection") as connection, \
                patch.object(client, "verify_instance", side_effect=StudioError("test")) as verify:
            channel = connection.return_value
            with self.assertRaises(StudioError):
                client.request("reading", {"op": "offer", "text": TEXT})
            channel.request.assert_not_called()
            verify.side_effect = None
            verify.return_value = "test"
            reply = channel.getresponse.return_value.__enter__.return_value
            reply.status = 200
            reply.read.return_value = b"{}"
            client.request("reading", {"op": "check"})
            self.assertEqual(channel.request.call_args.kwargs["headers"]["X-Voice-Control"], "test")
