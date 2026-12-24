"""Synthetic hook events and PCM fixtures only. Never use an account, GPU or speaker."""
import base64
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
import wave

from examples.agent_read_aloud import playback, read_aloud as app
from studio import client, settings


class HookTests(TestCase):
    event = dict(hook_event_name="Stop", session_id="thread", turn_id="turn",
                 last_assistant_message="已完成。", transcript_path="do-not-open")

    def send(self, event, source="codex"):
        raw = event if isinstance(event, bytes) else json.dumps(event).encode()
        with redirect_stdout(io.StringIO()) as output:
            app.hook(source, io.BytesIO(raw), "kimi", True)
        self.assertEqual(output.getvalue(), "{}\n")

    @patch.object(playback, "narrate")
    def test_only_main_reply_and_neutral_failure(self, narrate):
        for change in (dict(hook_event_name="SubagentStop"), dict(error=True), dict(agent_id="child"),
                       dict(agent_type="worker"), dict(turn_id=None), dict(last_assistant_message=" ")):
            self.send(self.event | change)
        self.send(b"{")
        self.send(b" " * 1048576 + json.dumps(self.event).encode())
        narrate.assert_not_called()
        narrate.side_effect = settings.StudioError("private")
        with patch.object(Path, "open", side_effect=AssertionError):
            self.send(self.event)
        narrate.assert_called_once_with(json.dumps(["codex", "thread", "turn"]), "已完成。", "kimi", True)

    @patch.object(app, "background")
    def test_antigravity_forwards_only_validated_id(self, background):
        cid = "11111111-2222-4333-8444-555555555555"
        event = dict(hookEventName="Stop", conversationId=cid, rootConversationId=cid, modelName="gemini-test",
                     terminationReason="NO_TOOL_CALL", lastUserInput="private", transcriptPath="not trusted")
        self.send(event | dict(error=True), "antigravity")
        background.assert_not_called()
        self.send(event, "antigravity")
        background.assert_called_once_with(cid, "kimi", True)

    @patch.object(playback, "narrate")
    @patch.object(app.antigravity, "final_reply", return_value=("key", "结束。"))
    def test_worker(self, read, narrate):
        app.hook("worker", io.BytesIO(b'["cid", 7]'), "kimi", False)
        read.assert_called_once_with("cid", 7)
        narrate.assert_called_once_with("key", "结束。", "kimi", False)

    def test_dot_protocol(self):
        key = b"A" * 64
        data = base64.b64encode("完成。".encode())
        for line in (b"tick", b"reply bad " + data, b"other " + key + b" " + data,
                     b"reply " + key + b" X", b"reply " + key + b" /w=="):
            self.assertIsNone(app.dot_reply(line))
        self.assertEqual(app.dot_reply(b"reply " + key + b" " + data + b"\r\n"),
                         ("dot:" + key.decode(), "完成。"))


def fixture(sample=b"\x00\x04", rate=24000):
    data = io.BytesIO()
    with wave.open(data, "wb") as dst:
        dst.setparams((1, 2, rate, 0, "NONE", ""))
        dst.writeframes((sample + b"\x00\x00") * 2400)
    return data.getvalue()


class PlaybackTests(TestCase):
    def setUp(self):
        self.studio = self.enterContext(patch.object(playback, "client"))
        self.play = self.enterContext(patch.object(playback, "play"))
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(settings, "HOME", self.home))
        self.status = dict(tts=True, preset_source="bundled", voices=[dict(id="kimi", preset=True)])
        self.studio.request.return_value = self.status
        self.result = dict(id="test", voice="kimi", text="完成。", temporary=True, warnings=[])
        self.studio.render.return_value = self.result

    def test_explicit_available_voice_only(self):
        self.assertTrue(playback.available("kimi"))
        self.status["preset_source"] = "external"
        self.assertFalse(playback.available("kimi"))
        self.assertFalse(playback.available("1" * 32))
        self.status["voices"].append(dict(id="1" * 32, preset=False))
        self.assertTrue(playback.available("1" * 32))
        self.status["tts"] = False
        self.assertFalse(playback.available("1" * 32))

    def test_no_service_start_or_fallback(self):
        playback.narrate("a", "版本 11。", "kimi", True)
        self.studio.request.assert_not_called()
        self.studio.request.side_effect = client.NotRunning()
        with self.assertRaises(client.NotRunning):
            playback.narrate("a", "完成。", "kimi", True)
        self.studio.start.assert_not_called()
        self.studio.render.assert_not_called()
        self.play.assert_not_called()

    def test_format_duration_clipping_and_noise(self):
        good = fixture()
        self.assertTrue(playback.playable(good, "完成。"))
        for wav in (b"bad", good[:-2], fixture(rate=8000), fixture(b"\0\0"), fixture(b"\xff\x7f"),
                    fixture(b"\x00\x10\x00\xf0"), fixture(b"\x00\x04" * 30)):
            self.assertFalse(playback.playable(wav, "完成。"))

    def test_warning_retries_before_fetching_audio(self):
        self.studio.render.side_effect = [self.result | dict(warnings=["请核对读音"]), self.result]
        self.studio.audio.return_value = fixture()
        self.assertEqual(playback.checked_audio("kimi", "完成。"), fixture())
        self.assertEqual(self.studio.render.call_count, 2)
        self.studio.audio.assert_called_once_with("test")

    def test_never_replay_after_preset_binding_changes(self):
        external = self.status | dict(preset_source="external")
        self.studio.request.side_effect = [self.status, external, external]
        self.studio.audio.return_value = fixture()
        with self.assertRaises(settings.StudioError):
            playback.checked_audio("kimi", "完成。")
        self.studio.render.assert_called_once()
        self.play.assert_not_called()

    def test_no_third_attempt_or_wrong_result(self):
        self.studio.audio.return_value = b"bad"
        self.assertIsNone(playback.checked_audio("kimi", "完成。"))
        self.assertEqual(self.studio.render.call_count, 2)
        for change in (dict(temporary=False), dict(text="别的内容"), dict(voice="other")):
            self.studio.render.return_value = self.result | change
            with self.assertRaises(settings.StudioError):
                playback.checked_audio("kimi", "完成。")
        self.assertEqual(self.studio.audio.call_count, 2)

    @skipUnless(sys.platform == "win32", "Windows byte-range lock")
    def test_full_path_with_overlap_and_deduplication(self):
        self.studio.audio.return_value = fixture()
        self.play.side_effect = lambda wav: playback.narrate("other", "完成。", "kimi", False)
        for key in ("first", "first", "second", "first"):
            playback.narrate(key, "版本 11，完成。", "kimi", True)
        self.assertEqual(self.play.call_count, 2)
        self.studio.render.assert_called_with(dict(text="完成。", voice="kimi", temporary=True), timeout=120)
        records = (self.home / "agent-read-aloud.lock").read_text("ascii").splitlines()
        self.assertEqual(len(records), 2)
        for token in records:
            self.assertRegex(token, "^[a-f0-9]{64}$")
