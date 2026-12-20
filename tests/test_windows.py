"""Offline checks for Windows-specific failures. Uses no recordings, model files or GPU."""
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from studio import cli, models, settings, torch_engine, windows_runtime
from studio.library import Profile
from studio.settings import StudioError


def file_spec(content):
    return dict(size=len(content), sha256=hashlib.sha256(content).hexdigest())


@contextmanager
def isolated_models():
    with TemporaryDirectory(prefix="Voice Studio 中文 ") as folder, ExitStack() as stack:
        home = Path(folder)
        for module in (settings, models, windows_runtime):
            stack.enter_context(patch.object(module, "HOME", home))
        for module in (settings, models):
            stack.enter_context(patch.object(module, "CONFIG", home / "settings.json"))
            stack.enter_context(patch.object(module, "WINDOWS", True))
        stack.enter_context(patch.object(models, "machine_info", return_value=dict(
            platform="Windows", arch="AMD64", supported=True, recommended="cpu-06")))
        stack.enter_context(patch.object(models, "candidates", side_effect=lambda kind, cfg:
            [home / "external" / kind, home / "models" / kind]))
        yield home


class WindowsSetupChecks(TestCase):
    def test_close_before_replacing_and_clean_failed_write(self):
        original = os.replace
        create = settings.tempfile.NamedTemporaryFile
        opened = []

        def track(**options):
            opened.append(create(**options))
            return opened[-1]

        def replace(source, target):
            self.assertTrue(opened[-1].closed)
            if target.name == "busy":
                raise PermissionError
            original(source, target)

        with TemporaryDirectory() as tmp, patch.object(settings.tempfile, "NamedTemporaryFile", track), \
                patch.object(settings.os, "replace", replace):
            root = Path(tmp)
            settings.save_json(root / "ok", {"name": "中文"})
            with self.assertRaises(PermissionError):
                settings.save_json(root / "busy", {})
            self.assertEqual([root / "ok"], list(root.iterdir()))
            self.assertEqual("中文", json.loads((root / "ok").read_text(encoding="utf-8"))["name"])

    def test_selected_model_and_asr_are_counted_separately(self):
        with isolated_models():
            cpu = models.plan()
            gpu = models.plan(profile="cuda-17")
            small = models.plan(profile="cuda-06", with_asr=True)
            self.assertEqual("cpu-06", cpu["profile"])
            self.assertEqual(2_516_100_816, cpu["model_download_bytes"])
            self.assertEqual(4_544_170_288, gpu["model_download_bytes"])
            self.assertEqual(cpu["model_download_bytes"] + 239_549_735, small["model_download_bytes"])
            self.assertGreater(gpu["package_bytes"], cpu["package_bytes"])
            self.assertEqual(settings.runtime_path("cuda-17"), settings.runtime_path("cuda-06"))
            self.assertNotEqual(settings.runtime_path("cuda-17"), settings.runtime_path("cpu-06"))

    def test_shared_files_are_verified_and_external_cache_is_preserved(self):
        specs = {"codec": file_spec(b"shared"), "model": file_spec(b"small")}
        with isolated_models() as home, patch.dict(models.MANIFEST, tts06=specs):
            large = home / "external" / "tts"
            small = home / "external" / "tts06"
            large.mkdir(parents=True)
            small.mkdir()
            (large / "codec").write_bytes(b"shared")
            (small / "model").write_bytes(b"wrong")
            self.assertEqual(5, models.plan(verify=True)["model_download_bytes"])
            (small / "model").write_bytes(b"small")
            info = models.plan(verify=True)
            self.assertEqual(0, info["model_download_bytes"])
            self.assertEqual(11, info["model_disk_bytes"])
            with patch.object(models, "urlopen", side_effect=AssertionError("unexpected network")):
                folder = models.install_component("tts06", {}, "huggingface")
                self.assertEqual(b"shared", (folder / "codec").read_bytes())
                self.assertEqual(0, models.plan(verify=True)["model_disk_bytes"])
            self.assertEqual(["codec"], [p.name for p in large.iterdir()])
            self.assertEqual(["model"], [p.name for p in small.iterdir()])

    def test_failed_probe_leaves_profile_and_downloads_untouched(self):
        with isolated_models() as home, patch.object(windows_runtime, "prepare", side_effect=StudioError("GPU")), \
                patch.object(models, "download") as fetch:
            settings.save_json(home / "settings.json", {"profile": "cpu-06"})
            with patch.object(models.shutil, "disk_usage", return_value=Mock(free=50_000_000_000)):
                with self.assertRaisesRegex(StudioError, "GPU"):
                    models.install(models.plan(profile="cuda-17"))
            self.assertEqual({"profile": "cpu-06"}, settings.config())
            fetch.assert_not_called()

    def test_smoke_needs_consent_and_never_installs_models(self):
        with patch("studio.diagnostics.smoke", return_value={"ok": True}) as smoke, \
                patch.object(models, "install", side_effect=AssertionError("unexpected installation")):
            flags = ["check", "--install-runtime", "--profile", "cpu-06", "--json"]
            with self.assertRaises(StudioError):
                cli.execute(cli.parser().parse_args(flags))
            smoke.assert_not_called()
            cli.execute(cli.parser().parse_args(flags + ["--yes", "--with-asr"]))
            smoke.assert_called_once_with("cpu-06", True)


class TorchAdapterChecks(TestCase):
    def setUp(self):
        self.model = Mock()
        self.model.generate_voice_clone.return_value = ([np.full(2400, 0.25)], 24000)
        factory = Mock()
        factory.from_pretrained.return_value = self.model
        with patch.object(torch_engine, "runtime", return_value=(Mock(), factory, "float32")):
            self.engine = torch_engine.TorchSpeech("model", "cpu")
        self.profile = Profile("test", "test", "原文", bytes(48000))

    def test_reference_lifetime_and_bad_samples(self):
        for _ in range(2):
            chunks = list(self.engine.stream("测试", self.profile, 13))
            self.assertEqual([4800], [len(chunk) for chunk in chunks])
        self.model.create_voice_clone_prompt.assert_called_once()
        self.profile.text = "更正后的原文"
        self.profile.temporary = True
        list(self.engine.stream("测试", self.profile, 13))
        self.assertEqual(2, self.model.create_voice_clone_prompt.call_count)
        self.assertIsNone(self.engine.current)
        self.model.generate_voice_clone.return_value = ([np.array([0, np.nan])], 24000)
        with self.assertRaisesRegex(StudioError, "音频"):
            list(self.engine.stream("测试", self.profile, 13))
        self.assertIsNone(self.engine.current)

    def test_cancel_interrupts_generation_and_removes_hook(self):
        cancel = Event()
        register = self.model.model.talker.register_forward_pre_hook

        def generate(**options):
            cancel.set()
            register.call_args.args[0]()
            self.fail("cancelled generation continued")

        self.model.generate_voice_clone.side_effect = generate
        with self.assertRaises(InterruptedError):
            list(self.engine.stream("一句话", self.profile, 13, cancel))
        register.return_value.remove.assert_called_once()
        self.assertIsNone(self.engine.current)
