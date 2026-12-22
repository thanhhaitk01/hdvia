import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from qa.foundation_version_contract import EMPTY_KNOWLEDGE_FIELDS
from qa.selfqa_package_audit import audit, build_tasks


class PackageAudit(unittest.TestCase):
    @patch.dict(os.environ, {"HDVIA_REQUIRE_LEARNED_STORE":"0", "HDVIA_LEARNING_CANDIDATE_ONLY":"0"})
    def test_empty_contract_and_no_inherited_ledger(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            for name, fields in EMPTY_KNOWLEDGE_FIELDS.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(fields))
            audit(root)
            with patch.dict(os.environ, HDVIA_REQUIRE_LEARNED_STORE="1"):
                with self.assertRaises(ValueError):
                    audit(root)
            for suffix in ("", ".sha256"):
                ledger = root / ("data/warehouse/validated_knowledge.jsonl" + suffix)
                ledger.touch()
                with self.assertRaises(ValueError):
                    audit(root)
                ledger.unlink()
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                audit(root)

    def test_source_leads_are_not_evidence(self):
        rows = [dict(case_id=k, question=k, status="INSUFFICIENT_DATA",
                     source_url="untrusted") for k in "abc"]
        rows[2]["status"] = "PASS"
        specs = {k: (k, "https://example.org/") for k in "abc"}
        report = dict(target_sha="a"*40, reference_checks=dict(cases=[], independent=dict(cases=rows)))
        task, = build_tasks(report, specs)
        self.assertEqual([r["case_id"] for r in task["checks"]], ["a","b"])
        self.assertFalse(task["publication_authorized"])
        self.assertFalse(task["verified"])
        self.assertNotIn("untrusted", str(task))
        rows.pop()
        with self.assertRaises(ValueError):
            build_tasks(report, specs)
        rows.append(rows[0])
        with self.assertRaises(ValueError):
            build_tasks(report, specs)
