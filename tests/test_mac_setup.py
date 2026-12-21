"""Exercise the no-Python entry with local fixtures. No real tool or model downloads."""
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
import zipfile

from studio.settings import ROOT


@skipUnless(sys.platform == "darwin" and platform.machine() == "arm64", "Apple Silicon shell")
class MacSetup(TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="HachiMic setup ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name) / "checkout"
        self.base.mkdir()
        self.home = Path(temp.name) / "data"
        self.env = {"HOME": str(self.base), "VOICE_HOME": str(self.home),
                    "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
        for folder in ("docs", "studio", "mac"):
            (self.base / folder).mkdir()
        plan = ROOT / "docs/install-plan.json"
        (self.base / "docs/install-plan.json").write_bytes(plan.read_bytes())
        self.catalog = json.loads((ROOT / "studio/catalog.json").read_text())
        shell = (ROOT / "mac/setup.sh").read_text()
        # Replace the only transport before the script can ever be run.
        shell = shell.replace("/usr/bin/curl", '"$HOME/fixture"')
        self.assertNotIn("curl", shell)
        (self.base / "mac/setup.sh").write_text(shell)
        tools = (ROOT / "mac/tools.sh").read_text().replace('PATH="$tools/bin:$PATH"', 'PATH="$tools/bin"')
        (self.base / "mac/tools.sh").write_text(tools)
        for entry in ("voice", "安装声音工作室.command"):
            (self.base / entry).write_text((ROOT / entry).read_text())
        (self.base / "voice").chmod(0o700)
        self.stub("fixture", """echo fetch >> "$HOME/log"
while [ "$1" != --output ]; do shift; done
case "$3" in
    *tar.gz) /bin/cp "$HOME/python.tar.gz" "$2" ;;
    *whl) /bin/cp "$HOME/uv.whl" "$2" ;;
    *) exit 1 ;;
esac""")
        self.stub("interpreter", """case "$*" in
    *" -c "*) echo 3.12 ;;
    *" doctor "*) echo '{"machine":{"supported":true},"estimated_download_bytes":20,"tool_download_bytes":0,"recommended_free_bytes":40,"disk_free_bytes":60}' ;;
    *" install "*) echo "$*" >> "$HOME/log" ;;
    *" open") echo opened >> "$HOME/log" ;;
    *) exit 1 ;;
esac""")
        with tarfile.open(self.base / "python.tar.gz", "w:gz") as bundle:
            bundle.add(self.base / "interpreter", arcname="python/bin/python3.12")
        version = self.catalog["mac"]["tools"]["uv"]["version"]
        with zipfile.ZipFile(self.base / "uv.whl", "w") as bundle:
            bundle.writestr(f"uv-{version}.data/scripts/uv", "#!/bin/sh\nexit 97\n")

    def stub(self, name, body):
        path = self.base / name
        path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        path.chmod(0o700)

    def use_fixtures(self):
        for name, filename in (("python", "python.tar.gz"), ("uv", "uv.whl")):
            content = (self.base / filename).read_bytes()
            self.catalog["mac"]["tools"][name].update(
                size=len(content), sha256=hashlib.sha256(content).hexdigest())

    def invoke(self, *args, answer=None, locale="zh_CN.UTF-8", entry="./voice"):
        (self.base / "studio/catalog.json").write_text(json.dumps(self.catalog))
        command = ["/bin/sh", entry, *args]
        env = dict(self.env, LANG=locale, LC_ALL=locale)
        options = dict(cwd=self.base, env=env, capture_output=True, encoding="utf-8",
                       errors="replace", timeout=12)
        if answer is None:
            return subprocess.run(command, stdin=subprocess.DEVNULL, **options)
        import os
        import pty
        master, slave = pty.openpty()
        try:
            os.write(master, answer.encode())
            return subprocess.run(command, stdin=slave, **options)
        finally:
            os.close(master)
            os.close(slave)

    def test_without_python_or_uv_plan_and_cancel_are_read_only(self):
        for option, total in (([], 4745005164), (["--with-asr"], 4984554899)):
            result = self.invoke("doctor", "--json", *option)
            self.assertEqual(result.returncode, 0, result.stderr)
            plan = json.loads(result.stdout)
            self.assertEqual(plan["missing_tools"], ["python", "uv"])
            self.assertFalse(plan["cache_verified"])
            self.assertEqual(plan["estimated_download_bytes"], total)
            self.assertEqual(plan["options"]["speech"]["estimated_download_bytes"], 4745005164)
            self.assertEqual(plan["options"]["speech_and_dictation"]["estimated_download_bytes"], 4984554899)
            self.assertEqual([t["id"] for t in plan["sources"]["tools"]], ["python", "uv"])
            self.assertTrue(all(t["sha256_pinned"] for t in plan["sources"]["tools"]))
            self.assertTrue(plan["sources"]["models"]["sha256_pinned"])
            self.assertNotIn("sha256_verified", plan["sources"]["models"])
            self.assertFalse(plan["sources"]["custom_detected"])
        for locale in ("zh_CN.UTF-8", "en_US.UTF-8"):
            for choice in ("q", "1", "2"):
                with self.subTest(locale=locale, choice=choice):
                    answer = "q\n\n" if choice == "q" else f"{choice}\nn\n\n"
                    result = self.invoke(entry="安装声音工作室.command", locale=locale, answer=answer)
                    self.assertIn("已取消", result.stderr)
                    self.assertIn("4.75 GB", result.stdout)
                    self.assertIn("4.98 GB", result.stdout)
                    self.assertIn("tools，按大小与 SHA-256 核验", result.stdout)
                    self.assertEqual("确认安装所选方案" in result.stdout, choice != "q")
                    self.assertFalse(self.home.exists())
                    self.assertFalse((self.base / "log").exists())
        self.assertNotEqual(self.invoke("setup", "--yes", "--tools", "uv").returncode, 0)
        self.assertFalse(self.home.exists())
        self.assertFalse((self.base / "log").exists())

    def test_bad_digest_is_not_activated(self):
        self.use_fixtures()
        self.catalog["mac"]["tools"]["python"]["sha256"] = "0" * 64
        result = self.invoke("setup", "--yes", "--tools", "python,uv")
        self.assertIn("摘要不符", result.stderr)
        self.assertFalse((self.home / "tools/python").exists())
        self.assertEqual((self.base / "log").read_text(), "fetch\n")

    def check_confirmed_setup(self, locale, choice, expected_install):
        self.use_fixtures()
        result = self.invoke(entry="安装声音工作室.command", locale=locale, answer=f"{choice}\ny\n\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        for tool in ("python", "uv"):
            self.assertIn(f"正在准备 {tool}，下载后先核验", result.stderr)
        second = self.invoke("setup", "--yes", "--json", locale=locale)
        self.assertEqual(second.returncode, 0, second.stderr)
        lines = (self.base / "log").read_text().splitlines()
        self.assertEqual(lines[:2], ["fetch", "fetch"])
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[2].endswith(expected_install))
        self.assertEqual(lines[3], "opened")
        self.assertTrue(lines[4].endswith("install --yes --json"))

    def test_chinese_utf8_confirm_speech_and_reuse(self):
        self.check_confirmed_setup("zh_CN.UTF-8", "1", "install --yes")

    def test_english_utf8_confirm_dictation_and_reuse(self):
        self.check_confirmed_setup("en_US.UTF-8", "2", "install --yes --with-asr")

    def test_cold_plan_blocks_checkout_voice_home_and_redacts_custom_sources(self):
        (self.base / "presets").mkdir(exist_ok=True)
        outside = self.base.parent
        (outside / "link_root").symlink_to(self.base)
        (outside / "link_future").symlink_to(self.base / "missing_inside")
        bad_homes = [
            self.base,
            self.base / "docs",
            self.base / ".isolated-home" / "data",
            outside / "link_root",
            outside / "link_root" / "nested" / "data",
            outside / "link_future" / "data",
        ]
        upper_checkout = outside / self.base.name.upper()
        if upper_checkout.exists() and upper_checkout.samefile(self.base):
            bad_homes.append(upper_checkout / "setup")
        for bad_home in bad_homes:
            saved = self.env["VOICE_HOME"]
            self.env["VOICE_HOME"] = str(bad_home)
            try:
                res = self.invoke("doctor", "--json")
                self.assertNotEqual(res.returncode, 0, str(bad_home))
                self.assertIn("源码目录之外", json.loads(res.stdout)["error"])
                self.assertFalse((self.base / ".isolated-home").exists())
                self.assertFalse((self.base / "setup").exists())
            finally:
                self.env["VOICE_HOME"] = saved

        secret = "https://fake-user:fake-token-987@mirror.example.invalid/fake-dir/wheels"
        self.env["PIP_INDEX_URL"] = secret
        self.env["HF_ENDPOINT"] = "https://fake-hf-123@hf.example.invalid"
        try:
            for locale in ("zh_CN.UTF-8", "en_US.UTF-8", "C"):
                res = self.invoke("doctor", "--json", locale=locale)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertNotIn("fake-token-987", res.stdout)
                self.assertNotIn("example.invalid", res.stdout)
                self.assertNotIn("/fake-dir", res.stdout)
                self.assertNotIn("fake-hf-123", res.stdout)
                data = json.loads(res.stdout)
                self.assertTrue(data["sources"]["custom_detected"])
                self.assertTrue(data["sources"]["review_required"])
                self.assertEqual(data["sources"]["packages"]["providers"], [])
                self.assertEqual(data["sources"]["models"]["providers"], [])
                self.assertEqual(data["sources"]["custom_env_vars"], ["PIP_INDEX_URL", "HF_ENDPOINT"])
                blocked = self.invoke("setup", "--yes", "--tools", "python,uv", locale=locale)
                self.assertNotEqual(blocked.returncode, 0)
                self.assertIn("自定义下载源", blocked.stderr)
                self.assertNotIn("fake-token-987", blocked.stderr)
                self.assertNotIn("example.invalid", blocked.stderr)
                self.assertFalse(self.home.exists())
        finally:
            self.env.pop("PIP_INDEX_URL", None)
            self.env.pop("HF_ENDPOINT", None)

    def test_default_home_legacy_detection_and_path_notice(self):
        fake_user = self.base.parent / "用户 目录"
        support = fake_user / "Library/Application Support"
        current = support / "HachiMic"
        legacy = support / "Voice Studio"
        fake_user.mkdir()
        self.env["HOME"] = str(fake_user)
        self.env.pop("VOICE_HOME", None)

        def assert_prompt(expected):
            result = self.invoke(entry="安装声音工作室.command", answer="q\n\n")
            self.assertIn("已取消", result.stderr)
            self.assertIn(str(expected), result.stdout)
            self.assertIn("不会卸载", result.stdout)
            self.assertFalse((fake_user / "log").exists())

        assert_prompt(current)
        self.assertFalse(current.exists())
        legacy.mkdir(parents=True)
        (legacy / "settings.json").write_text('{"profile":"other"}')
        assert_prompt(current)
        current.mkdir()
        (legacy / "settings.json").write_text('{"tts":"/model"}')
        assert_prompt(legacy)
        (legacy / "settings.json").unlink()
        (legacy / "voices").mkdir()
        (legacy / "takes").mkdir()
        assert_prompt(legacy)
        self.env["VOICE_HOME"] = "~/HachiMicCustom/data"
        assert_prompt(fake_user / "HachiMicCustom/data")
        self.assertFalse((fake_user / "HachiMicCustom").exists())
        report = self.invoke("doctor", "--json")
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertNotIn(str(fake_user), report.stdout)
