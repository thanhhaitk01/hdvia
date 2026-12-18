import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from research_completion_ledger import ResearchCompletionLedger

TASK={"task_id":"qa:task","entity_id":"qa:site","entity":"Điểm mẫu","question":"Lịch sử","domain":"HISTORY"}

class CompletionRevisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger=ResearchCompletionLedger(Path(self.tmp.name))
        self.ledger.mark(TASK,{"decision":"DONE"},{"status":"VERIFIED","independent_sources":2})

    def test_same_size_atomic_replace_invalidates_cache(self):
        old=self.ledger.path.read_text(encoding="utf8")
        replacement=old.replace('"DONE"','"HOLD"')
        self.assertEqual(len(old),len(replacement))
        other=self.ledger.path.with_suffix(".tmp")
        other.write_text(replacement,encoding="utf8")
        os.replace(other,self.ledger.path)
        self.assertFalse(self.ledger.is_completed(TASK))
        self.assertEqual(self.ledger.get(TASK)["decision"],"HOLD")

    def test_same_size_in_place_change_invalidates_cache(self):
        old=self.ledger.path.read_text(encoding="utf8")
        before=self.ledger.path.stat()
        self.ledger.path.write_text(old.replace('"DONE"','"HOLD"'),encoding="utf8")
        os.utime(self.ledger.path,ns=(before.st_atime_ns,before.st_mtime_ns))
        self.assertFalse(self.ledger.is_completed(TASK))

    def test_torn_journal_blocks_read_and_write(self):
        with self.ledger.path.open("a",encoding="utf8") as stream:
            stream.write('{"broken":')
        prior=self.ledger.path.read_bytes()
        with self.assertRaises(ValueError): self.ledger.get(TASK)
        with self.assertRaises(ValueError): self.ledger.mark(TASK,{"decision":"DONE"})
        self.assertEqual(self.ledger.path.read_bytes(),prior)

    def test_complete_invalid_row_not_skipped(self):
        with self.ledger.path.open("a",encoding="utf8") as stream:
            stream.write("{}\n")
        with self.assertRaises(ValueError): ResearchCompletionLedger(Path(self.tmp.name))

    def test_legacy_duplicate_keeps_last_state(self):
        row=self.ledger.get(TASK)
        duplicate={**row,"decision":"HOLD","status":"OPEN","version":"2.4.2"}
        with self.ledger.path.open("a",encoding="utf8") as stream:
            stream.write(json.dumps(duplicate)+"\n")
        self.assertEqual(self.ledger.get(TASK)["decision"],"HOLD")
        self.assertFalse(self.ledger.is_completed(TASK))

if __name__=="__main__":
    unittest.main()
