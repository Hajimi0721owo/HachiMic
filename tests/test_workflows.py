"""Regression cases from a real edit: corrected delivery, unchanged captions and other clips."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from studio import audio, cli, models
from studio.archive import Archive
from studio.bridge import Bridge
from studio.library import Library
from studio.settings import RATE, StudioError


class PresetChecks(TestCase):
    def test_fresh_library_has_one_ready_preset(self):
        with TemporaryDirectory() as folder, patch("studio.library.HOME", Path(folder)):
            library = Library(models.preset({}))
            self.assertEqual(library.listing(), [
                dict(id="kimi", name="预设音色1-哈基米", preset=True)
            ])
            voice = library.get("kimi")
            self.assertEqual(len(voice.pcm), 4 * RATE * 2)
            self.assertTrue(voice.text)
            with self.assertRaises(StudioError):
                library.remove("kimi")
            self.assertIsNone(models.preset({"diagnostic": True}))

    def test_bundled_pair_must_match_even_when_size_is_unchanged(self):
        sample = models.PRESET_SAMPLE
        with TemporaryDirectory() as folder:
            copy = Path(folder) / sample.name
            transcript = copy.with_suffix(".txt")
            copy.write_bytes(sample.read_bytes())
            with patch.object(models, "PRESET_SAMPLE", copy):
                self.assertIsNone(models.preset({}))
                transcript.write_bytes(sample.with_suffix(".txt").read_bytes())
                self.assertIsNotNone(models.preset({}))
                raw = copy.read_bytes()
                copy.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
                self.assertIsNone(models.preset({}))
                copy.write_bytes(raw)
                transcript.write_bytes(b"x" * transcript.stat().st_size)
                self.assertIsNone(models.preset({}))

    def test_legacy_binding_takes_priority_and_fails_closed(self):
        with TemporaryDirectory() as folder:
            sample = Path(folder) / "external.wav"
            description = Path(folder) / "preset.local.json"
            settings = {"kimi": str(sample)}
            with patch.object(models, "LOCAL_PRESET", description):
                sample.write_bytes(models.PRESET_SAMPLE.read_bytes())
                self.assertEqual(models.preset(settings), models.preset({}))
                sample.write_bytes(audio.wav(bytes(4 * RATE * 2)))
                self.assertIsNone(models.preset(settings))
                spec = dict(consent=True, name="旧绑定", text="测试", sha256=models.digest(sample),
                            size=sample.stat().st_size)
                description.write_text(json.dumps(spec), encoding="utf-8")
                self.assertEqual(models.preset(settings)[0], "旧绑定")
                spec["consent"] = False
                description.write_text(json.dumps(spec), encoding="utf-8")
                self.assertIsNone(models.preset(settings))

    def test_mac_default_never_picks_a_personal_recording(self):
        info = dict(tts=True, voices=[dict(id="custom", preset=False)])
        with patch.object(cli, "WINDOWS", False), patch.object(cli.client, "start", return_value=info):
            with patch.object(cli.client, "check") as check:
                with self.assertRaises(StudioError):
                    cli.execute(cli.parser().parse_args(["verify"]))
                check.assert_not_called()
                info["voices"].append(dict(id="kimi", preset=True))
                cli.execute(cli.parser().parse_args(["verify"]))
                check.assert_called_once_with(info, "kimi", output=None, bundled=False)


class WorkflowChecks(TestCase):
    def test_replacement_uses_selected_duration(self):
        with TemporaryDirectory() as folder, patch("studio.archive.HOME", Path(folder)):
            archive = Archive()
            first, old, new = ("a" * 32, "b" * 32, "c" * 32)
            for key, text, ms in [(first, "开场", 700), (old, "第三赛季", 800), (new, "第三！赛季", 1110)]:
                pcm = b"\x10\x00" * (ms * RATE // 1000)
                archive.save(dict(id=key, text=text, seed=7, speed=1), pcm)
            rows = [{"id": first}, {"id": new, "sub": "第三，赛季", "source": "scene4"}]
            with ZipFile(io.BytesIO(archive.bundle(rows, 240, "zip"))) as result:
                self.assertEqual(archive.read(first), result.read("clips/001.wav"))
                self.assertEqual(archive.read(new), result.read("clips/002.wav"))
                manifest = json.loads(result.read("script.json"))["lines"]
                self.assertEqual("scene4", manifest[1]["id"])
                self.assertEqual("第三！赛季", manifest[1]["tts"])
                self.assertIn("00:00:00,940 --> 00:00:02,050\n第三，赛季", result.read("voice.srt").decode())
                self.assertEqual(2050 * RATE * 2 // 1000, len(audio.decode_wav(result.read("voice.wav"))))

    def test_playback_interruption_rejects_late_reply(self):
        bridge = Bridge()
        room = bridge.start()
        bridge.browser("send", dict(room, text="讲故事"))
        first = bridge.agent("listen", room)["message"]
        bridge.agent("reply", dict(room, turn=first["turn"], text="从前有一座山。"))
        bridge.browser("playback", dict(room, state="stopped", played_ms=620))
        bridge.browser("send", dict(room, text="等一下"))
        second = bridge.agent("listen", room)["message"]
        self.assertEqual(second["playback"], dict(state="stopped", played_ms=620))
        with self.assertRaises(StudioError):
            bridge.agent("reply", dict(room, turn=first["turn"], text="过期的回答"))
        bridge.browser("end", room)
        with self.assertRaises(StudioError):
            bridge.agent("listen", room)

    def test_inverse_normalization_of_year_and_percent(self):
        self.assertEqual(audio.normalized("二零二七年，百分之三百"), audio.normalized("2027年，300%"))
        self.assertNotEqual(audio.normalized("二零二七"), audio.normalized("2026"))
