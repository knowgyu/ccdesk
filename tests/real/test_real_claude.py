"""What ccdesk relies on in the real Claude Code. Run: python3 tests/real/test_real_claude.py"""
import os
import sys
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rig import Rig, missing, wait_for


@unittest.skipIf(missing(), missing())
class RealClaude(unittest.TestCase):
    def setUp(self):
        self.rig = Rig()
        self.addCleanup(self.rig.close)
        self.sid = str(uuid.uuid4())
        self.rig.start("--session-id", self.sid)

    def answered(self, prompt):
        def done():
            rows = self.rig.rows(self.sid)
            asked = [i for i, r in enumerate(rows)
                     if r["type"] == "user" and r["message"]["content"] == prompt]
            return asked and any(r["type"] == "assistant" for r in rows[asked[-1]:])
        self.rig.prompt(prompt)
        wait_for(done, f"an answer to {prompt!r}")
        self.rig.wait_status("idle")

    def test_status_and_interrupt(self):
        rig = self.rig
        self.assertEqual(rig.record()["sessionId"], self.sid)
        self.assertEqual(rig.rows(self.sid), [])

        rig.prompt("SLOW please")
        rig.wait_status("busy")
        rig.wait_screen("slow slow")
        rig.key("Escape")
        rig.wait_status("idle")

        rig.prompt("RUNTOOL please")
        record = rig.wait_status("waiting")
        self.assertEqual(record["waitingFor"], "permission prompt")
        rig.wait_screen("Do you want")
        rig.key("Escape")
        rig.wait_status("idle")
        self.assertFalse((rig.work / "ccdesk_probe_file").exists())

        rig.prompt("RUNTOOL again")
        rig.wait_status("waiting")
        rig.approve()
        wait_for((rig.work / "ccdesk_probe_file").exists, "the approved command")
        rig.wait_status("idle")
        self.assertEqual(rig.model.blocked, [])

    def test_rename_then_clear(self):
        rig = self.rig
        self.answered("first question")
        rig.prompt("/rename 새 이름")
        title = {"type": "custom-title", "customTitle": "새 이름", "sessionId": self.sid}
        wait_for(lambda: title in rig.rows(self.sid), "the custom-title row")
        wait_for(lambda: rig.record().get("name") == "새 이름", "the name in the record")
        self.assertEqual(rig.record()["nameSource"], "user")

        rig.prompt("/clear")
        wait_for(lambda: rig.record().get("sessionId", self.sid) != self.sid, "a new sessionId")
        new = rig.record()["sessionId"]
        self.assertEqual(rig.record_path().name, f"{rig.pid}.json")
        # The name follows into the new conversation, whose file exists before any prompt.
        wait_for(lambda: dict(title, sessionId=new) in rig.rows(new), "the carried-over title")
        self.assertIn(title, rig.rows(self.sid))

    def test_exit_then_resume(self):
        rig = self.rig
        self.answered("remember this line")
        rig.prompt("/exit")
        wait_for(lambda: not rig.record_path().exists(), "the record to be removed")
        wait_for(lambda: not os.path.exists(f"/proc/{rig.pid}"), "the process to end")

        asked = len(rig.model.requests)
        rig.start("--resume", self.sid)
        self.assertEqual(rig.record()["sessionId"], self.sid)
        rig.wait_screen("remember this line")
        self.assertEqual(len(rig.model.requests), asked)
        self.answered("and another")


if __name__ == "__main__":
    unittest.main()
