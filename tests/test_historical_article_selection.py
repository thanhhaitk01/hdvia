"""Historical document pointers belong in review, never in automatic collection."""
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

import historical_province_references as history
from memory_brain import MemoryBrain
from source_intake_contract import scoped_review_candidates


class HistoricalArticleSelection(unittest.TestCase):
    def test_successor_and_historical_scope_deduplicate_shared_documents(self):
        documents = {url for _, names, url, _ in history.DOCUMENT_LEADS if "Quảng Nam" in names}
        self.assertGreaterEqual(len(documents), 3)
        for entity_id in ("adm:48", "province-pre-2025-06-12:Quảng Nam"):
            for domain in ("HISTORY", "CULTURE"):
                with self.subTest(entity_id=entity_id, domain=domain):
                    rows = scoped_review_candidates({"entity_id": entity_id, "domain": domain})
                    found = [r for r in rows if r["locator"] in documents]
                    self.assertCountEqual([r["locator"] for r in found], documents)
                    for row in found:
                        self.assertEqual(row["status"], "REFERENCE_ONLY_REVIEW_REQUIRED")
                        for flag in ("read_authorized", "automatic_collection", "independence_verified",
                                     "claim_verified", "publication_authorized"):
                            self.assertIs(row[flag], False)

    def test_uses_only_exact_catalogue_documents_not_supplied_or_shortened_urls(self):
        task = {"entity_id": "adm:31", "domain": "HISTORY",
                "historical_province_reference_leads": [{"document_leads": [{"url": "https://example.org/fake"}]}]}
        urls = {row["locator"] for row in scoped_review_candidates(task)}
        self.assertIn("https://hannom.vass.gov.vn/web/tchn/data/0406v.htm", urls)
        self.assertNotIn("https://example.org/fake", urls)
        for _, names, url, _ in history.DOCUMENT_LEADS:
            if "Hải Dương" in names and "?" in url:
                self.assertNotIn(url.split("?")[0], urls)
        for key, value in (("domain", "WEATHER"), ("entity_id", "province-pre-2025-06-12:Hải Phòng"),
                           ("entity_id", "dst:hai-phong")):
            other = scoped_review_candidates({**task, key: value})
            self.assertNotIn("https://hannom.vass.gov.vn/web/tchn/data/0406v.htm", {r["locator"] for r in other})

    def test_mismatched_or_unapproved_documents_are_not_review_candidates(self):
        row = history.reference_leads("adm:48", "HISTORY")[0]
        doc = row["document_leads"][0]
        changes = ({"scope_names": ["Hà Nội"]}, {"status": "UNREVIEWED"}, {"publication_authorized": True},
                   {"url": "http://example.org/page"}, {"url": "https://example.org/page#section"})
        documents = [{**doc, **change} for change in changes]
        with patch.object(history, "reference_leads", return_value=[{**row, "document_leads": documents}]):
            rows = scoped_review_candidates({"domain": "HISTORY", "entity_id": "adm:48"})
            self.assertFalse({doc["url"], "https://example.org/page", "http://example.org/page"}
                             & {r["locator"] for r in rows})

    def test_review_queue_prioritizes_two_publishers_without_reading_them(self):
        with TemporaryDirectory() as root, patch.dict("os.environ", {"HDVIA_TASK_CHECKPOINT_BACKEND": "file"}):
            memory = MemoryBrain(root, runtime_root=root)
            tasks = [{"domain": "HISTORY", "entity_id": code} for code in ("adm:48", "adm:31")]
            queue = memory.source_review_queue(tasks, limit=2)
            self.assertEqual(queue["additional_external_calls"], 0)
            self.assertFalse(queue["publication_authorized"])
            self.assertEqual(queue["selected"], 2)
            self.assertEqual(len({r["locator"].split("/")[2] for r in queue["rows"]}), 2)
            for row in queue["rows"]:
                self.assertTrue(row["exact_catalogue_scope_hint"])
                self.assertFalse(row["read_authorized"])
                self.assertFalse(row["publication_authorized"])
            self.assertFalse(memory.path.exists())
