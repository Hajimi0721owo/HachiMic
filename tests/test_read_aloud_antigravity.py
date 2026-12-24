import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from examples.agent_read_aloud import antigravity as app


class AntigravityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve() / "brain"
        self.enterContext(patch.object(app, "_BRAIN", root))
        self.sleep = self.enterContext(patch.object(app.time, "sleep"))
        self.cid = "11111111-2222-4333-8444-555555555555"
        self.path = root / self.cid / ".system_generated" / "logs" / "transcript.jsonl"
        self.path.parent.mkdir(parents=True)
        self.answer = dict(type="PLANNER_RESPONSE", source="MODEL", status="DONE",
                           model="gemini-test", content="公开答复", thought="private")

    def write(self, *rows):
        self.path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def test_stop_scope_and_independent_worker_validation(self):
        event = dict(conversationId=self.cid, rootConversationId=self.cid, modelName="gemini-test",
                     hookEventName="Stop", terminationReason="NO_TOOL_CALL", transcriptPath="ignored")
        self.assertEqual(app.conversation(event), self.cid)
        for change in (dict(rootConversationId="other"), dict(modelName="notgemini"), dict(error=True),
                       dict(hookEventName="Start"), dict(toolCalls=[{}]), dict(terminationReason="ABORT"),
                       dict(transcriptPath=r"C:\antigravity-cli\log"), dict(transcriptPath="/antigravity-ide/log"),
                       dict(conversationId="..", rootConversationId="..")):
            self.assertIsNone(app.conversation(event | change))
        with patch.object(app, "_latest") as read:
            self.assertIsNone(app.final_reply("../other", time.time()))
            read.assert_not_called()

    def test_flush_and_turn_identity(self):
        self.sleep.side_effect = lambda delay: self.write(self.answer)
        first = app.final_reply(self.cid, time.time())
        self.assertEqual(first[1], "公开答复")
        self.assertRegex(first[0], "^[0-9a-f]{64}$")
        self.assertEqual(first, app.final_reply(self.cid, time.time()))
        self.write(self.answer, dict(type="USER_INPUT"), self.answer)
        self.assertNotEqual(first[0], app.final_reply(self.cid, time.time())[0])

    def test_no_fallback_to_an_earlier_turn(self):
        for change in (dict(type="USER_INPUT"), dict(source="TOOL"), dict(status="CANCELLED"),
                       dict(status="PENDING"), dict(model="other"), dict(tool_calls=[{}]),
                       dict(type="TOOL_CALL"), dict(truncated_fields=["content"]),
                       dict(truncatedFields=["toolCalls"]), dict(content="")):
            self.write(self.answer, self.answer | change)
            self.assertIsNone(app.final_reply(self.cid, time.time()))
        self.write(self.answer)
        with self.path.open("ab") as stream:
            stream.write(b'{"status":')
        self.assertIsNone(app.final_reply(self.cid, time.time()))

    def test_reject_stale_and_linked_files(self):
        self.write(self.answer)
        self.assertIsNone(app.final_reply(self.cid, time.time() + 60))
        self.path.with_name("alias").hardlink_to(self.path)
        self.assertIsNone(app.final_reply(self.cid, time.time()))
