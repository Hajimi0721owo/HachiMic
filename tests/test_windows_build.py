"""No Windows process or dependency installation is needed for these checks."""
import unittest
from unittest.mock import Mock, patch

from studio import windows_runtime as runtime
from studio.settings import ROOT, StudioError


class WindowsBuildTests(unittest.TestCase):
    def test_build_and_architecture_boundaries(self):
        for arch, build, supported in [
            ("AMD64", 19044, False), ("AMD64", 19045, True), ("AMD64", 19046, False),
            ("AMD64", 21999, False), ("AMD64", 22000, True), ("AMD64", 26100, True),
            ("ARM64", 19045, False), ("x86", 19045, False), ("ARM64", 22631, False),
        ]:
            with self.subTest(arch=arch, build=build), patch.object(
                runtime, "windows_version", return_value=(arch, build)
            ):
                self.assertEqual(runtime.supported_windows(arch, build), supported)
                if supported:
                    runtime.require_windows()
                else:
                    with self.assertRaises(StudioError):
                        runtime.require_windows()

    def test_nvidia_does_not_change_windows_10_default(self):
        with patch.object(runtime.ctypes, "windll", create=True), \
                patch.object(runtime.shutil, "which", return_value="mock"), \
                patch.object(runtime.subprocess, "CREATE_NO_WINDOW", 0, create=True), \
                patch.object(runtime.subprocess, "run", return_value=Mock(stdout=b"610, 8192, 7000")):
            for build, recommended in [(19045, "cpu-06"), (22631, "cuda-17")]:
                with patch.object(runtime, "windows_version", return_value=("AMD64", build)):
                    info = runtime.machine_info()
                self.assertTrue(info["supported"])
                self.assertEqual(info["experimental"], build == 19045)
                self.assertEqual(info["recommended"], recommended)
                self.assertEqual(runtime.selection({"profile": "cuda-06"}, None, info), "cuda-06")

    def test_bootstrap_and_preflight_guards(self):
        scripts = ROOT / "windows"
        self.assertIn("($buildNumber -ne 19045) -and ($buildNumber -lt 22000)",
                      (scripts / "bootstrap.ps1").read_text("ascii"))
        self.assertIn("($buildNumber -eq 19045) -or ($buildNumber -ge 22000)",
                      (scripts / "preflight.ps1").read_text("ascii"))
        command = (ROOT / "voice.cmd").read_bytes()
        self.assertNotIn(b"\n", command.replace(b"\r\n", b""))

    def test_older_build_stops_before_runtime_creation_or_service_launch(self):
        from studio import cli, diagnostics, models

        with patch.object(runtime, "windows_version", return_value=("AMD64", 19044)), \
                patch.object(cli, "WINDOWS", True), patch.object(diagnostics, "WINDOWS", True), \
                patch.object(models, "reject_custom_wheel_sources"), \
                patch.object(runtime, "private_dir", side_effect=AssertionError("runtime creation")), \
                patch.object(cli, "runtime_path", side_effect=AssertionError("service launch")), \
                patch.object(diagnostics.tempfile, "TemporaryDirectory", side_effect=AssertionError("probe")):
            with self.assertRaisesRegex(StudioError, "19045"):
                runtime.prepare("cpu-06", False)
            with self.assertRaisesRegex(StudioError, "19045"):
                diagnostics.smoke("cpu-06", False)
            with self.assertRaisesRegex(StudioError, "19045"):
                cli.execute(cli.parser().parse_args(["serve"]))
