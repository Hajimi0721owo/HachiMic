"""Pure-stdlib offline tests for single-pass dual preflight, sources, ModelScope cache and VOICE_HOME."""
from contextlib import ExitStack
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from studio import cli, diagnostics, models, settings, windows_runtime
from studio.settings import ROOT, StudioError
from tools.install_plan import build


def tiny_spec(payload: bytes):
    return dict(size=len(payload), sha256=hashlib.sha256(payload).hexdigest())


class PreflightOptimizationChecks(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.sandbox = Path(stack.enter_context(TemporaryDirectory(prefix="HachiMic preflight ")))
        self.fake_user = self.sandbox / "user-home"
        self.fake_user.mkdir()
        self.home = self.sandbox / "voice-data"
        for mod in (settings, models, windows_runtime):
            stack.enter_context(patch.object(mod, "HOME", self.home))
        for mod in (settings, models):
            stack.enter_context(patch.object(mod, "CONFIG", self.home / "settings.json"))
            stack.enter_context(patch.object(mod, "WINDOWS", False))
        stack.enter_context(patch.object(cli, "WINDOWS", False))
        stack.enter_context(patch.object(cli, "HOME", self.home))
        stack.enter_context(patch.object(diagnostics, "WINDOWS", False))
        stack.enter_context(patch.object(Path, "home", return_value=self.fake_user))
        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in (*models.CUSTOM_WHEEL_VARS, *models.CUSTOM_MODEL_VARS,
                         "VOICE_TTS_DIR", "VOICE_ASR_DIR", "HF_HOME", "HF_HUB_CACHE",
                         "MODELSCOPE_CACHE")
        }
        clean_env.update(
            HOME=str(self.fake_user),
            VOICE_HOME=str(self.home),
            HF_HOME=str(self.sandbox / "hf"),
            HF_HUB_CACHE=str(self.sandbox / "hf" / "hub"),
            MODELSCOPE_CACHE=str(self.sandbox / "ms"),
            HACHIMIC_PY312="python3.12",
            PIP_CERT="/etc/ssl/cert.pem",
            UV_OFFLINE="1",
            UV_PYTHON_DOWNLOADS="never",
            HF_HUB_OFFLINE="1",
        )
        stack.enter_context(patch.dict(os.environ, clean_env, clear=True))
        stack.enter_context(patch.object(models, "machine_info", return_value={
            "platform": "Darwin", "arch": "arm64", "supported": True, "chip": "Apple M5",
        }))
        stack.enter_context(patch.object(models.shutil, "which", return_value="/usr/local/bin/uv"))
        stack.enter_context(patch.object(models.shutil, "disk_usage",
                                         return_value=Mock(free=40_000_000_000)))
        self.subproc = stack.enter_context(patch.object(models.subprocess, "run"))
        stack.enter_context(patch.object(models, "urlopen", side_effect=AssertionError("network")))

    def test_single_command_returns_both_options_and_hashes_each_file_once(self):
        static = build()
        self.assertEqual(static, json.loads((ROOT / "docs/install-plan.json").read_text("utf-8")))
        mac = static["profiles"]["apple-silicon"]
        with patch.dict(os.environ, {"HACHIMIC_PY312": ""}), \
                patch.object(models.shutil, "which", return_value=None):
            no_tools = models.plan(verify=True)
            self.assertEqual([t["id"] for t in no_tools["sources"]["tools"]], ["python", "uv"])
            self.assertTrue(all(t["sha256_pinned"] for t in no_tools["sources"]["tools"]))
            self.assertTrue(all("sha256_verified" not in t for t in no_tools["sources"]["tools"]))

        cold = models.plan(verify=True)
        self.assertTrue(cold["cache_verified"])
        self.assertFalse(models.plan(verify=False)["cache_verified"])
        self.assertTrue(cold["sources"]["models"]["sha256_pinned"])
        self.assertNotIn("sha256_verified", cold["sources"]["models"])
        self.assertFalse(cold["components"][0]["verified"])
        for opt_name in ("speech", "speech_and_dictation"):
            self.assertEqual(
                cold["options"][opt_name]["estimated_download_bytes"],
                mac[opt_name]["estimated_download_bytes"],
            )
            self.assertEqual(
                cold["options"][opt_name]["recommended_free_bytes"],
                mac[opt_name]["recommended_free_bytes"],
            )
        self.assertEqual(cold["estimated_download_bytes"],
                         cold["options"]["speech"]["estimated_download_bytes"])
        with_asr = models.plan(verify=True, with_asr=True)
        self.assertEqual(with_asr["estimated_download_bytes"],
                         with_asr["options"]["speech_and_dictation"]["estimated_download_bytes"])

        # Verify SHA-256 digest runs at most once per file during a single dual-budget doctor pass.
        fake_manifest = {
            "tts": {"a.bin": tiny_spec(b"tts-bytes"), "tok.bin": tiny_spec(b"shared-tok")},
            "tts06": {"a.bin": tiny_spec(b"small"), "tok.bin": tiny_spec(b"shared-tok")},
            "asr": {"asr.onnx": tiny_spec(b"asr-bytes")},
        }
        tts_dir = self.sandbox / "hf/hub/models--Qwen--Qwen3-TTS-12Hz-1.7B-Base/snapshots/rev1"
        asr_dir = self.sandbox / (
            "hf/hub/models--csukuangfj--sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
            "/snapshots/rev1"
        )
        tts_dir.mkdir(parents=True)
        asr_dir.mkdir(parents=True)
        (tts_dir / "a.bin").write_bytes(b"tts-bytes")
        (tts_dir / "tok.bin").write_bytes(b"shared-tok")
        (asr_dir / "asr.onnx").write_bytes(b"asr-bytes")

        real_digest = models.digest
        hashed = []

        def counting_digest(path):
            hashed.append(Path(path))
            return real_digest(path)

        with patch.dict(models.MANIFEST, fake_manifest, clear=True), \
                patch.object(models, "digest", side_effect=counting_digest):
            verified = models.plan(verify=True)
        self.assertEqual(len(hashed), 3)
        self.assertEqual(len(set(hashed)), 3)
        self.assertEqual(verified["options"]["speech"]["model_download_bytes"], 0)
        self.assertEqual(verified["options"]["speech_and_dictation"]["model_download_bytes"], 0)
        self.assertFalse(self.home.exists())

    def test_windows_dual_options_match_static_profiles(self):
        static = build()["profiles"]
        for mod in (settings, models):
            mod.WINDOWS = True
        cli.WINDOWS = True
        for profile in ("cpu-06", "cuda-06", "cuda-17"):
            with patch.object(models, "machine_info", return_value={
                "platform": "Windows", "arch": "AMD64", "supported": True, "recommended": profile,
            }), patch.object(models.shutil, "which", return_value=None):
                report = models.plan(verify=True, profile=profile)
            self.assertEqual(report["profile"], profile)
            self.assertEqual(report["sources"]["packages"]["providers"], ["PyPI", "PyTorch"])
            self.assertTrue(report["sources"]["models"]["sha256_pinned"])
            self.assertNotIn("sha256_verified", report["sources"]["models"])
            uv_tool = next(t for t in report["sources"]["tools"] if t["id"] == "uv")
            self.assertTrue(uv_tool["sha256_pinned"])
            self.assertNotIn("sha256_verified", uv_tool)
            for opt_name in ("speech", "speech_and_dictation"):
                self.assertEqual(
                    report["options"][opt_name]["estimated_download_bytes"],
                    static[profile][opt_name]["estimated_download_bytes"],
                )
                self.assertEqual(
                    report["options"][opt_name]["recommended_free_bytes"],
                    static[profile][opt_name]["recommended_free_bytes"],
                )

    def test_custom_sources_never_leak_secrets_and_install_cannot_bypass_guard(self):
        clean = models.plan(verify=True)
        self.assertFalse(clean["sources"]["custom_detected"])
        self.assertEqual(clean["sources"]["packages"]["providers"], ["PyPI"])

        secrets_env = {
            "UV_INDEX_URL": "https://fake-user:fake-token-42@mirror.example.invalid/fake-dir/simple",
            "PIP_FIND_LINKS": "/nonexistent-fake-wheelhouse/wheels",
            "HF_ENDPOINT": "https://fake-hf-99@hf.example.invalid",
        }
        forbidden = ("fake-token-42", "example.invalid", "/fake-dir", "/nonexistent-fake-wheelhouse", "fake-hf-99")
        with patch.dict(os.environ, secrets_env):
            report = models.plan(verify=True)
            serialized = json.dumps(report, ensure_ascii=False)
            for token in forbidden:
                self.assertNotIn(token, serialized)
            self.assertTrue(report["sources"]["custom_detected"])
            self.assertTrue(report["sources"]["review_required"])
            self.assertEqual(report["sources"]["packages"]["providers"], [])
            self.assertEqual(report["sources"]["packages"]["status"], "custom_review_required")
            self.assertEqual(report["sources"]["models"]["providers"], [])
            self.assertEqual(report["sources"]["models"]["status"], "custom_review_required")
            self.assertEqual(
                report["sources"]["custom_env_vars"],
                ["UV_INDEX_URL", "PIP_FIND_LINKS", "HF_ENDPOINT"],
            )

            buf = io.StringIO()
            with patch("sys.stdout", buf):
                cli.show_plan(report)
            human = buf.getvalue()
            self.assertIn("自定义下载源", human)
            for token in forbidden:
                self.assertNotIn(token, human)

            with self.assertRaisesRegex(StudioError, "自定义下载源") as ctx:
                cli.execute(cli.parser().parse_args(["install", "--yes", "--json"]))
            for token in forbidden:
                self.assertNotIn(token, str(ctx.exception))
            self.subproc.assert_not_called()
            self.assertFalse(self.home.exists())

            with self.assertRaisesRegex(StudioError, "自定义下载源"):
                windows_runtime.prepare("cpu-06", False)
            with patch.object(diagnostics, "WINDOWS", True):
                with self.assertRaisesRegex(StudioError, "自定义下载源"):
                    diagnostics.smoke("cpu-06", False)

    def test_modelscope_cache_all_seven_layouts_snapshots_priority_and_isolation(self):
        fake_manifest = {
            "tts": {"cfg.json": tiny_spec(b"cfg-17"), "tok.bin": tiny_spec(b"shared-codec")},
            "tts06": {"cfg.json": tiny_spec(b"cfg-06"), "tok.bin": tiny_spec(b"shared-codec")},
            "asr": {"asr.onnx": tiny_spec(b"asr-ok")},
        }
        escaped_repo = "Qwen/Qwen3-TTS-12Hz-1___7B-Base"
        literal_repo = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
        dashed_repo = "Qwen--Qwen3-TTS-12Hz-1.7B-Base"
        rev = models.MODELS["tts"]["revision"]

        with patch.dict(models.MANIFEST, fake_manifest, clear=True):
            # Default ~/.cache/modelscope/models/<owner>--<name>/snapshots/<rev> when MODELSCOPE_CACHE unset,
            # and strictly isolated when MODELSCOPE_CACHE is set to an empty folder.
            default_snap = self.fake_user / ".cache/modelscope/models" / dashed_repo / "snapshots" / rev
            default_snap.mkdir(parents=True)
            (default_snap / "cfg.json").write_bytes(b"cfg-17")
            (default_snap / "tok.bin").write_bytes(b"shared-codec")

            isolated = models.plan(verify=True)
            self.assertEqual(isolated["options"]["speech"]["model_download_bytes"], 18)

            with patch.dict(os.environ, {"MODELSCOPE_CACHE": ""}):
                from_default_snap = models.plan(verify=True)
                self.assertEqual(from_default_snap["options"]["speech"]["model_download_bytes"], 0)
                self.assertEqual(from_default_snap["components"][0]["source"], "external")

            # Also verify legacy default ~/.cache/modelscope/hub/models/<escaped and literal>.
            for item in (default_snap / "cfg.json", default_snap / "tok.bin"):
                item.unlink()
            legacy_default = self.fake_user / ".cache/modelscope/hub/models" / escaped_repo
            legacy_default.mkdir(parents=True)
            (legacy_default / "cfg.json").write_bytes(b"cfg-17")
            (legacy_default / "tok.bin").write_bytes(b"shared-codec")
            with patch.dict(os.environ, {"MODELSCOPE_CACHE": ""}):
                self.assertEqual(models.plan(verify=True)["options"]["speech"]["model_download_bytes"], 0)

            # All 7+ explicit MODELSCOPE_CACHE layouts (including new modelscope_hub snapshots).
            for idx, subpath in enumerate((
                Path("models") / dashed_repo / "snapshots" / rev,
                Path("models") / dashed_repo / "snapshots" / "other-commit",
                Path("hub/models") / dashed_repo / "snapshots" / rev,
                Path("models") / escaped_repo,
                Path(escaped_repo),
                Path("hub/models") / escaped_repo,
                Path("models") / literal_repo,
                Path(literal_repo),
            )):
                ms_root = self.sandbox / f"ms-case-{idx}"
                folder = ms_root / subpath
                folder.mkdir(parents=True)
                (folder / "cfg.json").write_bytes(b"cfg-17")
                (folder / "tok.bin").write_bytes(b"wrong-len-12")
                with patch.dict(os.environ, {"MODELSCOPE_CACHE": str(ms_root)}):
                    self.assertEqual(models.plan(verify=False)["model_download_bytes"], 0)
                    self.assertEqual(models.plan(verify=True)["model_download_bytes"], 12)
                    (folder / "tok.bin").write_bytes(b"shared-codec")
                    verified = models.plan(verify=True)
                    self.assertEqual(verified["model_download_bytes"], 0)
                    self.assertTrue(verified["components"][0]["verified"])
                    reused = models.install_component("tts", {}, "modelscope")
                    self.assertEqual(reused, folder)
                    self.assertFalse((self.home / "models/tts").exists())

            # Priority: VOICE_TTS_DIR overrides MODELSCOPE_CACHE; cross-variant snapshot reuses shared file.
            ms_partial = self.sandbox / "ms-partial"
            small_snap = (
                ms_partial / "models/Qwen--Qwen3-TTS-12Hz-0.6B-Base/snapshots/rev06"
            )
            small_snap.mkdir(parents=True)
            (small_snap / "cfg.json").write_bytes(b"cfg-06")
            (small_snap / "tok.bin").write_bytes(b"shared-codec")
            with patch.dict(os.environ, {"MODELSCOPE_CACHE": str(ms_partial)}):
                partial = models.plan(verify=True)
                self.assertEqual(partial["model_download_bytes"], len(b"cfg-17"))
                self.assertEqual(partial["model_disk_bytes"], len(b"cfg-17") + len(b"shared-codec"))

                explicit = self.sandbox / "explicit-tts"
                explicit.mkdir()
                (explicit / "cfg.json").write_bytes(b"cfg-17")
                (explicit / "tok.bin").write_bytes(b"shared-codec")
                with patch.dict(os.environ, {"VOICE_TTS_DIR": str(explicit)}):
                    self.assertEqual(models.locate("tts", {}, verify=True), explicit)

    def test_voice_home_inside_checkout_symlink_or_case_alias_is_rejected(self):
        fake_root = self.sandbox / "candidate"
        (fake_root / "docs").mkdir(parents=True)
        for dep in ("requirements.txt", "constraints-mac.txt"):
            (fake_root / dep).write_text("", encoding="utf-8")
        distinct_sibling = self.sandbox / "candidate-external"
        distinct_sibling.mkdir()
        regular_file = self.sandbox / "plain-file"
        regular_file.write_text("not a dir", encoding="utf-8")

        link_to_root = self.sandbox / "sym-root"
        link_to_root.symlink_to(fake_root)
        link_to_future = self.sandbox / "sym-future"
        link_to_future.symlink_to(fake_root / "uncreated")

        bad_targets = [
            fake_root,
            fake_root / "docs",
            fake_root / ".isolated-home" / "data",
            link_to_root,
            link_to_root / "nested" / "data",
            link_to_future / "child",
        ]
        upper_alias = self.sandbox / "CANDIDATE"
        if upper_alias.exists() and os.path.samefile(upper_alias, fake_root):
            bad_targets.append(upper_alias / "setup")
            bad_targets.append(upper_alias / "DOCS" / "nested")

        with patch.object(settings, "ROOT", fake_root), patch.object(models, "ROOT", fake_root):
            for bad in bad_targets:
                resolved = Path(bad).expanduser().resolve()
                with patch.object(models, "HOME", resolved), \
                        patch.object(settings, "HOME", resolved):
                    with self.assertRaisesRegex(StudioError, "源码目录之外", msg=str(bad)):
                        models.plan(verify=False)
                    with self.assertRaisesRegex(StudioError, "源码目录之外", msg=str(bad)):
                        models.plan(verify=True)
                self.assertFalse((fake_root / ".isolated-home").exists())
                self.assertFalse((fake_root / "setup").exists())

            # Distinct sibling directory (different inode) must remain allowed.
            ext_target = (distinct_sibling / "setup").resolve()
            with patch.object(models, "HOME", ext_target), \
                    patch.object(settings, "HOME", ext_target):
                self.assertTrue(models.plan(verify=False)["machine"]["supported"])

            for file_target in (regular_file, regular_file / "child"):
                with patch.object(models, "HOME", file_target), \
                        patch.object(settings, "HOME", file_target):
                    with self.assertRaisesRegex(StudioError, "普通文件"):
                        models.plan(verify=False)

    def test_windows_cmd_scripts_preserve_crlf_and_preflight_guards(self):
        import re
        import subprocess

        def logical_cmd_lines(cmd_text):
            expanded = (
                cmd_text
                .replace("%VS_PS%", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
                .replace("%VS_ROOT%", "C:\\Users\\workspace\\HachiMic-Windows-Preview\\")
                .replace("%VOICE_HOME%", "C:\\Users\\workspace\\AppData\\Local\\Voice Studio")
            )
            return re.sub(r"\^\r?\n", "", expanded).splitlines()

        overlong = ['"%VS_PS%" -Command ^', *[f'"s{i}-' + ("x" * 90) + ';" ^' for i in range(90)], '"exit 0"']
        for sep in ("\r\n", "\n"):
            self.assertGreater(max(len(c) for c in logical_cmd_lines(sep.join(overlong))), 8191)

        cmd_texts = {}
        for rel in ("voice.cmd", "windows/preflight.cmd", "windows/bootstrap.cmd"):
            raw = (ROOT / rel).read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), rel)
            text = raw.decode("ascii")
            self.assertIn(b"\r\n", raw, rel)
            stripped = raw.replace(b"\r\n", b"")
            self.assertNotIn(b"\n", stripped, f"bare LF found in {rel}")
            self.assertNotIn(b"\r", stripped, f"bare CR found in {rel}")
            self.assertLess(max(len(c) for c in logical_cmd_lines(text)), 1500, rel)
            cmd_texts[rel] = text

        ps_texts = {}
        for name in ("assert-home.ps1", "preflight.ps1", "bootstrap.ps1"):
            raw = (ROOT / "windows" / name).read_bytes()
            self.assertFalse(raw.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")), name)
            text = raw.decode("ascii")
            if b"\r\n" in raw:
                self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), name)
                self.assertNotIn(b"\r", raw.replace(b"\r\n", b""), name)
            else:
                self.assertNotIn(b"\r", raw, name)
            norm = text.replace("\r\n", "\n")
            self.assertFalse(norm.endswith("\n\n"), f"trailing blank line in {name}")
            self.assertRegex(norm.rstrip("\n"), r"\}\n\nexit 1\Z", name)
            self.assertIsNone(re.search(r"\breturn\s*,", norm), f"double-wrap comma return in {name}")
            self.assertIsNone(re.search(r"if\s*\([^)]*\)\s*\{\s*@\(\)\s*\}", norm), name)
            ps_texts[name] = norm

        banned = re.compile(
            r"(?i)(-ExecutionPolicy\b|Set-ExecutionPolicy\b|Unblock-File\b|"
            r"Invoke-Expression\b|\biex\b|ScriptBlock\]::Create|-EncodedCommand\b|\s-File\b)"
        )
        for label, body in (*cmd_texts.items(), *ps_texts.items()):
            self.assertIsNone(banned.search(body), label)

        guard_stdin = '-Command - < "%VS_ROOT%windows\\assert-home.ps1"'
        for rel, target in (
            ("windows/preflight.cmd", '-Command - < "%VS_ROOT%windows\\preflight.ps1"'),
            ("windows/bootstrap.cmd", '-Command - < "%VS_ROOT%windows\\bootstrap.ps1"'),
        ):
            self.assertLess(cmd_texts[rel].index(guard_stdin), cmd_texts[rel].index(target), rel)

        self.assertIn("Assert-ExternalHome", ps_texts["assert-home.ps1"])
        self.assertIn("ReparsePoint", ps_texts["assert-home.ps1"])
        self.assertNotIn(">", cmd_texts["windows/preflight.cmd"])
        preflight = ps_texts["preflight.ps1"]
        self.assertIsNone(
            re.search(r"\b(CreateDirectory|WriteAllText|Out-File|Set-Content|New-Item)\b", preflight)
        )
        for token in (
            *models.CUSTOM_WHEEL_VARS, *models.CUSTOM_MODEL_VARS,
            "MODELSCOPE_CACHE", "Replace('.', '___')", "speech_and_dictation", "custom_review_required",
            "Test-LegacyVoiceHome", "$voiceHome",
        ):
            self.assertIn(token, preflight)
        self.assertIn(":pick_home", cmd_texts["voice.cmd"])
        self.assertIn("HachiMic", cmd_texts["voice.cmd"])
        self.assertIn("Voice Studio", cmd_texts["voice.cmd"])
        self.assertIn("custom-source", ps_texts["bootstrap.ps1"])

        if os.name == "nt":
            comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
            win_home = self.sandbox / "win-preflight-home"
            base_env = {
                **os.environ,
                "USERPROFILE": str(self.fake_user),
                "LOCALAPPDATA": str(self.sandbox / "localappdata"),
                "VOICE_HOME": str(win_home),
            }

            def run_voice(args, extra_env=None):
                proc = subprocess.Popen(
                    [comspec, "/d", "/c", str(ROOT / "voice.cmd"), *args],
                    cwd=str(ROOT),
                    env={**base_env, **(extra_env or {})},
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                )
                out, err = proc.communicate(timeout=30)
                return proc.returncode, out, err

            code, out, err = run_voice(["plan", "--profile", "cpu-06", "--json"])
            self.assertEqual(code, 0, err or out)
            self.assertFalse(win_home.exists())
            clean_plan = json.loads(out)
            self.assertEqual(clean_plan["sources"]["custom_env_vars"], [])
            self.assertEqual(clean_plan["sources"]["packages"]["providers"], ["PyPI", "PyTorch"])
            self.assertEqual(clean_plan["sources"]["models"]["providers"], ["Hugging Face"])
            self.assertEqual(clean_plan["options"]["speech"]["models"], ["tts06"])
            self.assertIsInstance(clean_plan["sources"]["tools"], list)
            self.assertIsInstance(clean_plan["components"], list)

            secret_env = {
                "UV_INDEX_URL": "https://win_secret_tok_1@corp.example/simple",
                "HF_ENDPOINT": "https://win_secret_tok_2@hf.example",
            }
            code, out, err = run_voice(["plan", "--profile", "cpu-06", "--json"], secret_env)
            self.assertEqual(code, 0, err or out)
            for leaked in ("win_secret_tok_1", "win_secret_tok_2", "corp.example", "hf.example"):
                self.assertNotIn(leaked, out + err)
            custom_plan = json.loads(out)
            self.assertEqual(custom_plan["sources"]["custom_env_vars"], ["UV_INDEX_URL", "HF_ENDPOINT"])
            self.assertEqual(custom_plan["sources"]["packages"]["providers"], [])
            self.assertEqual(custom_plan["sources"]["models"]["providers"], [])

            for bad_home in (ROOT, ROOT / "docs"):
                code, out, _ = run_voice(["plan", "--profile", "cpu-06", "--json"], {"VOICE_HOME": str(bad_home)})
                self.assertNotEqual(code, 0)
                self.assertIn("error", json.loads(out))

            # Use the native batch and PowerShell entry with no VOICE_HOME override.
            local_app = self.sandbox / "Local AppData"
            legacy = local_app / "Voice Studio"
            legacy.mkdir(parents=True)
            for profile, expected in (("other", "HachiMic"), ("cpu-06", "Voice Studio")):
                (legacy / "settings.json").write_text(json.dumps({"profile": profile}), encoding="utf-8")
                code, out, err = run_voice(["plan", "--profile", "cpu-06"],
                                           {"VOICE_HOME": "", "LOCALAPPDATA": str(local_app)})
                self.assertEqual(code, 0, err or out)
                self.assertIn(str((local_app / expected).resolve()), out)
                self.assertIn("不会卸载", out)
                self.assertFalse((local_app / "HachiMic").exists())

    def test_default_home_priority_and_legacy_recognition_rules(self):
        for platform, parent, marker in (
            ("darwin", self.fake_user / "Library/Application Support", "runtime/bin/python"),
            ("win32", self.fake_user / "AppData/Local", "tools/cli/Scripts/python.exe"),
        ):
            env = {"LOCALAPPDATA": str(parent)}
            current = parent / "HachiMic"
            legacy = parent / "Voice Studio"
            with self.subTest(platform=platform):
                self.assertEqual(settings.resolve_home(platform, self.fake_user, env), current.resolve())
                self.assertFalse(current.exists())
                legacy.mkdir(parents=True)
                current.mkdir()
                config = legacy / "settings.json"
                for other in ("{}", "{bad", '{"profile":[]}', '{"profile":"other"}'):
                    config.write_text(other, encoding="utf-8")
                    self.assertEqual(settings.resolve_home(platform, self.fake_user, env), current.resolve())
                for record in ({"tts": "/weights"}, {"profile": "cuda-06"}):
                    config.write_text(json.dumps(record), encoding="utf-8")
                    self.assertEqual(settings.resolve_home(platform, self.fake_user, env), legacy.resolve())
                config.unlink()
                (legacy / marker).parent.mkdir(parents=True)
                (legacy / marker).touch()
                self.assertEqual(settings.resolve_home(platform, self.fake_user, env), legacy.resolve())
                env["VOICE_HOME"] = str(self.home)
                self.assertEqual(settings.resolve_home(platform, self.fake_user, env), self.home.resolve())
                self.assertFalse(self.home.exists())

    def test_windows_welcome_shows_path_before_confirming(self):
        output = io.StringIO()
        machine = dict(supported=True, recommended="cpu-06", platform="Windows", arch="AMD64")
        with patch.object(cli, "WINDOWS", True), patch.object(models, "machine_info", return_value=machine), \
                patch("sys.stdout", output), patch("sys.stdin.isatty", return_value=True), \
                patch("builtins.input", return_value="q"), patch.object(models, "install") as install:
            cli.welcome()
        self.assertIn(str(self.home), output.getvalue())
        self.assertIn("不会卸载", output.getvalue())
        install.assert_not_called()
        self.assertFalse(self.home.exists())
