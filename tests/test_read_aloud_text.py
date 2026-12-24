import unittest

from examples.agent_read_aloud.text import phrases


class ReplyTextTests(unittest.TestCase):
    def test_default_keeps_languages_numbers_and_punctuation(self):
        text = "## 进度\n**Ready**, 3.5 *seconds*. 今天用了 Windows 11！"
        self.assertEqual(phrases(text), ["进度 Ready, 3.5 seconds. 今天用了 Windows 11！"])

    def test_chinese_option_skips_whole_clauses(self):
        text = "我改好了，支援 Windows 11，你再试试。这里有三份,用时３秒；还有Ａ版！结束。"
        self.assertEqual(phrases(text, chinese_only=True), ["我改好了，你再试试。这里有三份。结束。"])
        self.assertEqual(phrases("用时 3.5 秒。", chinese_only=True), [])

    def test_link_label_and_visible_code(self):
        text = "请看[说明](https://example.org/doc(1))，运行 `demo.py`，完成。"
        self.assertEqual(phrases(text, chinese_only=True), ["请看说明，完成。"])
        self.assertEqual(phrases(text), ["请看说明，运行，完成。"])

    def test_hide_non_prose(self):
        text = r"""开始。
````py
print('hidden')
```
hidden
````
姓名 | 地点
---|---
甲 | 乙
<table>
<tr><td>隐藏</td></tr>
</table>
<!-- hidden -->
<analysis>隐藏</analysis>
<input type="hidden" value="hidden">
![截图](pic.png)
https://example.org/hidden
C:\Users\Example\file.txt
/tmp/hidden
::example{key="hidden"}
结束。
<oai-mem-citation>
private notes"""
        for mode in (False, True):
            self.assertEqual(phrases(text, chinese_only=mode), ["开始。 结束。"])

    def test_sensitive_lines_and_unclosed_blocks(self):
        text = """公开。
**密码**：不应朗读
api_key = hidden
Authorization: Bearer hidden
-----BEGIN PRIVATE KEY-----
hidden
-----END PRIVATE KEY-----
收到。
~~~text
hidden"""
        for mode in (False, True):
            self.assertEqual(phrases(text, chinese_only=mode), ["公开。 收到。"])

    def test_bounded_chunks_prefer_sentences(self):
        first = "这是第一段。" * 10
        second = "下" * 75
        self.assertEqual(phrases(first + second), [first, second])
        self.assertEqual(phrases("中" * 1200), ["中" * 120] * 10)
        for value in ("文" * 1201, " " * 32768 + "文", None, 1, "……", "\x00控制符", "\ud800"):
            self.assertEqual(phrases(value), [])
