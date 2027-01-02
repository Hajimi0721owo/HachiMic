"""Rename only the public label. Source audio and voice IDs stay intact."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from studio import models
from studio.library import Library
from studio.service import Studio
from studio.settings import StudioError


class RenameTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        home = patch("studio.library.HOME", self.home)
        home.start()
        self.addCleanup(home.stop)
        self.key = "a" * 32
        self.other = "b" * 32
        self.original = "测试音色甲"
        voices = self.home / "voices"
        voices.mkdir()
        for key, label in [(self.key, self.original), (self.other, "测试音色乙")]:
            data = dict(version=1, name=label, text="今日もよろしく。", consent_at=100,
                        pcm=base64.b64encode(b"\x01\x02" * 24000).decode())
            (voices / (key + ".voice")).write_text(json.dumps(data), encoding="utf8")
        self.lib = Library(models.preset({}))
        self.studio = Studio.__new__(Studio)
        self.studio.library = self.lib

    def test_rename_persists_without_touching_recording_or_identity(self):
        before = {p.name: p.read_bytes() for p in self.lib.root.glob("*.voice")}
        ids = list(self.lib.items)
        original = self.lib.get(self.key)
        result = self.studio.act("rename", dict(id=self.key, name="  示例 · 日常  ", previous=self.original))
        self.assertEqual(result, dict(id=self.key, name="示例 · 日常"))
        self.assertEqual(self.lib.get(self.key).name, result["name"])
        new = Library(models.preset({}))
        self.assertEqual(list(new.items), ids)
        self.assertEqual(new.listing(), self.lib.listing())
        updated = new.get(self.key)
        self.assertEqual(updated.name, result["name"])
        self.assertEqual((original.key, original.text, original.pcm), (updated.key, updated.text, updated.pcm))
        self.assertEqual(before, {p.name: p.read_bytes() for p in new.root.glob("*.voice")})
        with self.assertRaises(StudioError):
            new.rename(self.key, "另一页", previous=self.original)
        new.remove(self.key)
        self.assertFalse((new.root / (self.key + ".name.json")).exists())

    def test_protect_preset_and_validate_names(self):
        for key in ["kimi", "draft-test", "f" * 32, "../bad", None]:
            with self.subTest(key=key), self.assertRaises(StudioError):
                self.lib.rename(key, "新名字")
        for value in ["", "   ", "a\nb", "x" * 25, None, {}, self.lib.items[self.other].lower(),
                      self.lib.items["kimi"]]:
            with self.subTest(value=value), self.assertRaises(StudioError):
                self.lib.rename(self.key, value)
        self.lib.rename(self.key, self.original)
        self.assertEqual(list(self.lib.root.glob("*.name.json")), [])
        self.lib.rename(self.key, "花" * 24)
        self.assertEqual(self.lib.get(self.key).name, "花" * 24)

    def test_write_failure_leaves_previous_label(self):
        self.lib.rename(self.key, "原名")
        with patch("studio.library.save_json", side_effect=OSError), self.assertRaises(OSError):
            self.lib.rename(self.key, "失败时不生效")
        self.assertEqual(self.lib.get(self.key).name, "原名")
        self.assertEqual(Library(None).get(self.key).name, "原名")

    def test_saved_scene_and_language_survive_reload_and_rename(self):
        source = self.lib.root / (self.key + ".voice")
        raw = source.read_bytes()
        original = self.lib.auditions[self.key].copy()
        new = dict(language="Chinese", scene="讲解", text="你看，这里只差了一个字。")
        self.assertEqual(original["language"], "Japanese")
        data = dict(id=self.key, name="示例名", previous=self.original,
                    audition=new, previous_audition=original)
        result = self.studio.act("edit-voice", data)
        self.assertEqual(result["audition"], new)
        self.lib.rename(self.key, "新名字")
        loaded = Library(None)
        self.assertEqual(loaded.auditions[self.key], new)
        self.assertEqual(loaded.get(self.key).name, "新名字")
        self.assertEqual(loaded.get(self.key).text, "今日もよろしく。")
        self.assertEqual(source.read_bytes(), raw)
        self.assertEqual(loaded.auditions[self.other]["language"], "Japanese")
        with self.assertRaises(StudioError):
            loaded.edit(self.key, "新名字", previous_audition=original, audition=original)
        loaded.remove(self.key)
        self.assertNotIn(self.key, loaded.auditions)
        self.assertFalse(source.with_suffix(".name.json").exists())

    def test_name_and_preview_are_atomic_and_old_label_files_still_work(self):
        alias = self.lib.root / (self.key + ".name.json")
        alias.write_text(json.dumps("旧显示名"), encoding="utf8")
        lib = Library(None)
        self.assertEqual(lib.items[self.key], "旧显示名")
        original = lib.listing()
        preview = dict(language="Japanese", scene="疲惫", text="少し休もうか。")
        for patch_data in (dict(language="invalid"), dict(scene="!!"), dict(scene=[]),
                           dict(text=" "), dict(text="字" * 301), dict(text="<|foo")):
            with self.subTest(fields=list(patch_data)), self.assertRaises(StudioError):
                lib.edit(self.key, "新显示名", audition={**preview, **patch_data})
        with patch("studio.library.save_json", side_effect=OSError), self.assertRaises(OSError):
            lib.edit(self.key, "新显示名", audition=preview)
        self.assertEqual(lib.listing(), original)
        self.assertEqual(Library(None).listing(), original)

    def test_language_defaults_and_no_greeting_for_custom_voices(self):
        from studio.auditions import initial
        for transcript, expected_language in [
            ("ちょっと待って。", "Japanese"),
            ("今天天气不错。", "Chinese"),
            ("", "Chinese"),
        ]:
            with self.subTest(transcript=transcript):
                line = initial(transcript)
                self.assertEqual((line["scene"], line["language"]), ("日常", expected_language))
                self.assertNotIn("哈基麦", line["text"])

    def test_edit_keeps_voice_id_and_source_record_immutable(self):
        source = self.lib.root / (self.key + ".voice")
        before_bytes = source.read_bytes()
        before_record = json.loads(before_bytes.decode("utf8"))
        original_profile = self.lib.get(self.key)
        audition = dict(language="Chinese", scene="吐槽", text="这里需要再确认一下。")
        self.lib.edit(self.key, "改名后的示例", audition=audition)
        reloaded = Library(None)
        after_bytes = source.read_bytes()
        after_record = json.loads(after_bytes.decode("utf8"))
        reloaded_profile = reloaded.get(self.key)
        self.assertEqual(before_bytes, after_bytes)
        self.assertEqual(after_record["name"], before_record["name"])
        self.assertEqual(reloaded_profile.key, original_profile.key)
        self.assertEqual(reloaded_profile.text, original_profile.text)
        self.assertEqual(reloaded_profile.pcm, original_profile.pcm)
