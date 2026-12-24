"""Windows 10 x64 compatibility checks. Offline; uses no models or GPU."""
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from studio import windows_runtime
from studio.settings import ROOT


class WindowsBuildSupportChecks(TestCase):
    def machine(self, build, arch_env="AMD64", machine="AMD64"):
        version = Mock(build=build)
        fake_windll = Mock()
        fake_windll.kernel32.GlobalMemoryStatusEx.return_value = 0
        with patch.object(sys, "getwindowsversion", return_value=version, create=True), \
                patch.dict(os.environ, {"PROCESSOR_ARCHITEW6432": arch_env}, clear=False), \
                patch.object(platform, "machine", return_value=machine), \
                patch.object(windows_runtime.shutil, "which", return_value=None), \
                patch.object(windows_runtime.ctypes, "windll", fake_windll, create=True):
            return windows_runtime.machine_info()

    def test_windows_10_and_11_x64_are_supported(self):
        for build in (10240, 17763, 19041, 19045, 22000, 22631):
            with self.subTest(build=build):
                info = self.machine(build)
                self.assertEqual("Windows", info["platform"])
                self.assertEqual("AMD64", info["arch"])
                self.assertEqual(build, info["build"])
                self.assertTrue(info["supported"])

    def test_older_windows_and_non_x64_remain_unsupported(self):
        self.assertFalse(self.machine(10239)["supported"])
        self.assertFalse(self.machine(19045, arch_env="x86", machine="x86")["supported"])
        self.assertFalse(self.machine(19045, arch_env="ARM64", machine="ARM64")["supported"])

    def test_scripts_do_not_gate_on_windows_11_only(self):
        for rel in ("windows/preflight.ps1", "windows/bootstrap.ps1"):
            text = (ROOT / rel).read_text("ascii")
            self.assertNotIn("22000", text, rel)
            self.assertIn("10240", text, rel)
        self.assertIn("Windows 10/11 x64", (ROOT / "voice.cmd").read_text("ascii"))

    @skipUnless(os.name == "nt" and sys.getwindowsversion().build >= 10240, "Windows 10+ desktop")
    def test_real_windows_preflight_accepts_this_machine(self):
        comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
        custom_vars = (
            "UV_INDEX", "UV_DEFAULT_INDEX", "UV_INDEX_URL", "UV_EXTRA_INDEX_URL",
            "UV_FIND_LINKS", "UV_PYTHON_INSTALL_MIRROR", "UV_PYPI_INDEX_URL", "UV_CONFIG_FILE",
            "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_FIND_LINKS", "PIP_CONFIG_FILE",
        )
        with TemporaryDirectory(prefix="HachiMic-win10 ") as tmp:
            env = {k: v for k, v in os.environ.items() if k not in custom_vars}
            env["VOICE_HOME"] = str(Path(tmp) / "home")
            for args in (["plan", "--profile", "cpu-06", "--json"], ["check", "--json"]):
                completed = subprocess.run(
                    [comspec, "/d", "/c", str(ROOT / "voice.cmd"), *args],
                    cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, encoding="utf-8", timeout=60,
                )
                self.assertEqual(0, completed.returncode, completed.stderr or completed.stdout)
                report = json.loads(completed.stdout)
                self.assertTrue(report["machine"]["supported"])
                self.assertEqual(sys.getwindowsversion().build, report["machine"]["build"])
            self.assertFalse(Path(env["VOICE_HOME"]).exists())

    @skipUnless(os.name == "nt" and sys.getwindowsversion().build >= 10240, "Windows 10+ desktop")
    def test_bootstrap_platform_guard_accepts_this_machine(self):
        powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
            "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        self.assertTrue(powershell.is_file())
        custom_vars = (
            "UV_INDEX", "UV_DEFAULT_INDEX", "UV_INDEX_URL", "UV_EXTRA_INDEX_URL",
            "UV_FIND_LINKS", "UV_PYTHON_INSTALL_MIRROR", "UV_PYPI_INDEX_URL", "UV_CONFIG_FILE",
            "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_FIND_LINKS", "PIP_CONFIG_FILE",
            "VS_SMOKE", "VS_UV",
        )
        with TemporaryDirectory(prefix="HachiMic-bootstrap ") as tmp:
            env = {k: v for k, v in os.environ.items() if k not in custom_vars}
            env.update(VS_ROOT=str(ROOT), VOICE_HOME=str(Path(tmp) / "home"), VS_UV="1")
            with open(ROOT / "windows/bootstrap.ps1", "rb") as script:
                completed = subprocess.run(
                    [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "-"],
                    stdin=script, env=env, capture_output=True, timeout=60,
                )
            self.assertEqual(0, completed.returncode, completed.stdout.decode("utf-8", "replace"))
            self.assertTrue((Path(tmp) / "home" / "tools").is_dir())
