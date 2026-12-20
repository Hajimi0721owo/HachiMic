"""No network, package manager, personal recordings or model weights are needed."""
from contextlib import ExitStack
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from studio import audio, cli, client, models, service, settings
from studio.settings import RATE, ROOT, StudioError
from tools.install_plan import build


class SetupChecks(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(TemporaryDirectory()))
        for module in (models, settings):
            stack.enter_context(patch.object(module, "HOME", self.home))
            stack.enter_context(patch.object(module, "CONFIG", self.home / "settings.json"))
            stack.enter_context(patch.object(module, "WINDOWS", False))
        stack.enter_context(patch.object(cli, "WINDOWS", False))
        stack.enter_context(patch.dict(models.os.environ, HACHIMIC_PY312="python3.12"))
        stack.enter_context(patch.object(models, "machine_info", return_value={"supported": True}))
        stack.enter_context(patch.object(models, "candidates", side_effect=lambda kind, cfg:
                                         [self.home / "models" / kind]))
        stack.enter_context(patch.object(models.shutil, "which", return_value="uv"))
        stack.enter_context(patch.object(models.shutil, "disk_usage", return_value=Mock(free=20_000_000_000)))
        self.process = stack.enter_context(patch.object(models.subprocess, "run"))
        stack.enter_context(patch.object(models, "urlopen", side_effect=AssertionError("network")))
        self.start = stack.enter_context(patch.object(client, "start"))

    def test_static_plan_and_cold_estimates(self):
        static = json.loads((ROOT / "docs/install-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(static, build())
        mac = static["profiles"]["apple-silicon"]
        for asr, name in [(False, "speech"), (True, "speech_and_dictation")]:
            plan = models.plan(True, with_asr=asr)
            self.assertEqual(plan["estimated_download_bytes"], mac[name]["estimated_download_bytes"])
            self.assertEqual(plan["recommended_free_bytes"], mac[name]["recommended_free_bytes"])
            self.assertEqual(plan["preset_source"], "bundled")
        self.process.assert_not_called()
        self.assertFalse(list(self.home.iterdir()))

    def test_no_consent_or_missing_space_never_runs_installer(self):
        args = cli.parser().parse_args(["install", "--json"])
        with self.assertRaisesRegex(StudioError, "明确确认"):
            cli.execute(args)
        chosen = models.plan()
        chosen["disk_free_bytes"] = 1
        with self.assertRaisesRegex(StudioError, "空间不足"):
            models.install(chosen)
        self.process.assert_not_called()

    def test_private_binding_is_not_read_by_preflight_or_auto_preview(self):
        settings.save_json(settings.CONFIG, {"kimi": "untrusted"})
        args = cli.parser().parse_args(["verify", "--voice", "kimi", "--bundled"])
        with patch.object(models, "preset", side_effect=AssertionError("read a voice")):
            self.assertEqual(models.plan(True)["preset_source"], "external")
            with self.assertRaisesRegex(StudioError, "外部绑定"):
                cli.execute(args)
        self.start.assert_not_called()

    def test_legacy_server_requires_manual_voice_check(self):
        self.start.return_value = dict(tts=True, voices=[dict(id="kimi", preset=True)])
        args = cli.parser().parse_args(["verify", "--voice", "kimi", "--bundled"])
        with patch.object(client, "check") as check, self.assertRaisesRegex(StudioError, "未试音"):
            cli.execute(args)
        check.assert_not_called()

    def test_restarted_server_rechecks_preset_before_render(self):
        app = service.Studio.__new__(service.Studio)
        app.renders = Mock()
        app.preset_source = "external"
        with self.assertRaisesRegex(StudioError, "随附预设"):
            app.act("render-bundled", {"voice": "kimi"})
        app.renders.submit.assert_not_called()
        app.preset_source = "bundled"
        app.act("render-bundled", {"voice": "kimi"})
        app.renders.submit.assert_called_once_with(
            dict(text=settings.GREETING, voice="kimi", seed=13, temporary=True))

    def test_fresh_mac_without_dictation_installs_only_speech(self):
        with patch.object(models, "install_component", return_value=self.home / "tts") as component:
            models.install(models.plan(True))
        component.assert_called_once()
        self.assertEqual(component.call_args.args[0], "tts")
        self.assertFalse(settings.config()["with_asr"])
        self.assertIn(str(ROOT / "constraints-mac.txt"), self.process.call_args.args[0])

    def test_interrupted_asr_keeps_fresh_speech_and_leaves_upgrade_unchanged(self):
        tts = self.home / "tts"
        for prior in (None, {"tts": "original", "custom": True}):
            if prior:
                settings.save_json(settings.CONFIG, prior)
            with patch.object(models, "install_component", side_effect=[tts, OSError()]):
                with self.assertRaisesRegex(StudioError, "听写模型未就绪"):
                    models.install(models.plan(True, with_asr=True))
            self.assertEqual(settings.config(), prior or {"tts": str(tts), "with_asr": False})

    def test_download_resumes_after_interruption_and_checks_digest(self):
        import hashlib
        data = b"test-weights"
        target = self.home / "models" / "tts" / "model"
        target.parent.mkdir(parents=True)
        target.with_suffix(".part").write_bytes(data[:4])
        spec = dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())
        response = io.BytesIO(data[4:])
        response.status = 206
        response.headers = {"Content-Range": "bytes 4-11/12"}
        with patch.object(models, "urlopen", return_value=response) as fetch, patch("sys.stderr", io.StringIO()):
            models.download("tts", "model", spec, "modelscope")
        request = fetch.call_args.args[0]
        self.assertEqual(request.get_header("Range"), "bytes=4-")
        self.assertEqual(request.host, "www.modelscope.cn")
        self.assertEqual(target.read_bytes(), data)

    def test_save_verified_audio_once_even_if_recognition_fails(self):
        output = self.home / "welcome.wav"
        sound = audio.wav(b"\x00\x10" * RATE * 2)
        self.start.return_value = dict(tts=True, asr=True, preset_source="bundled",
                                       voices=[dict(id="kimi", preset=True)])
        args = cli.parser().parse_args(["verify", "--bundled", "--voice", "kimi", "--out", str(output)])
        job = dict(id="test", duration=2, first_ms=5, infer_ms=10)
        with patch.object(client, "render", return_value=job) as render, \
                patch.object(client, "audio", return_value=sound), \
                patch.object(client, "transcribe", side_effect=StudioError("offline")):
            result = cli.execute(args)
            self.assertTrue(result["synthesis"])
            self.assertEqual(result["asr_check"], "failed")
            self.assertEqual(Path(result["file"]).read_bytes(), sound)
            with self.assertRaisesRegex(StudioError, "已存在"):
                cli.execute(args)
            render.assert_called_once()
            self.assertTrue(render.call_args.kwargs["bundled"])
