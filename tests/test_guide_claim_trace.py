"""Replay the approved evidence path with an isolated synthetic file store."""
import json
import os
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import knowledge_layer
from knowledge_cognition import build_guide_narrative, plan_query, synthesize


FILE_ONLY_ENV = {"VERCEL_ENV": "qa", "HDVIA_PRODUCTION_LEDGER_READ": "0",
                 "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "file", "HDVIA_TASK_CHECKPOINT_BACKEND": "file"}
SUBJECTS = (
    {"entity_id": "qa:trace:site-a", "name": "Bến Mô Phỏng", "entity_type": "DESTINATION",
     "recognition_status": "CATALOG", "is_geographic": True},
    {"entity_id": "qa:trace:site-b", "name": "Đồi Mô Phỏng", "entity_type": "DESTINATION",
     "recognition_status": "CATALOG", "is_geographic": True},
)
TOPICS = {"topic:09": "lịch sử", "topic:18": "văn hóa", "topic:27": "kiến trúc"}


def reviewed_claim(subject, topic, value, suffix):
    claim_id = f"{subject['entity_id']}:{suffix}"
    url = f"https://example.invalid/qa/{claim_id}"
    return {"knowledge_id": claim_id, "entity_id": subject["entity_id"], "entity": subject["name"],
            "topic_id": topic, "value": value, "status": "VERIFIED", "revision": 1,
            "publication_status": "APPROVED_FOR_PUBLICATION", "sources": [url],
            "provenance": [{"source": "Tư liệu giả lập", "url": url, "locator": "Đoạn 1"}]}


def narration_result(subject, mode, form):
    delivery = {"ON_COACH": "trên xe", "ON_SITE": "tại điểm"}[mode]
    medium = "bài viết thuyết minh" if form == "ARTICLE" else "bài thuyết minh"
    query = f"Soạn {medium} {delivery} về {', '.join(TOPICS.values())} của {subject['name']}"
    recognition = {"entities": [subject], "purpose": "GUIDE_SCRIPT", "mention_spans": [],
                   "ambiguities": [], "unresolved_specific": []}
    with knowledge_layer.knowledge_read_scope():
        return synthesize(plan_query(query, recognition, "GUIDE_SCRIPT"))

def fact(text,claim,year=None):
    return {"value":text,"event_year":year,"claim_ids":[claim],"source":"HDVIA Verified Knowledge Warehouse",
            "source_urls":["https://example.invalid/test"]}

class GuideClaimTraceTests(unittest.TestCase):
    def test_packaged_evidence_in_both_modes_and_formats(self):
        reviewed = [reviewed_claim(s, topic, f"Tư liệu {label} giả lập của {s['name']}.", topic)
                    for s in SUBJECTS for topic, label in TOPICS.items()]
        revoked = reviewed_claim(SUBJECTS[0], "topic:09", "Dữ kiện đã thu hồi.", "revoked")
        candidate = reviewed_claim(SUBJECTS[1], "topic:18", "Dữ kiện đang chờ duyệt.", "candidate")
        seed_rows = [r for r in reviewed if r["topic_id"] != "topic:27"] + [revoked]
        archived = [r for r in reviewed if r["topic_id"] == "topic:27"]
        archived += [{"knowledge_id": revoked["knowledge_id"], "status": "REVOKED", "revision": 2},
                     {**candidate, "status": "CANDIDATE", "publication_status": "REVIEW_REQUIRED"}]
        with TemporaryDirectory() as folder, patch.dict(os.environ, FILE_ONLY_ENV):
            seed = Path(folder, "typed_knowledge_seed_v3.json")
            ledger = Path(folder, "validated_knowledge.jsonl")
            seed.write_text(json.dumps({"records": seed_rows}, ensure_ascii=False), encoding="utf-8")
            snapshot = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in archived).encode("utf-8")
            ledger.write_bytes(snapshot)
            ledger.with_suffix(".jsonl.sha256").write_text(sha256(snapshot).hexdigest(), encoding="ascii")
            with patch.multiple(knowledge_layer, TYPED_SEED_FILE=str(seed), PACKAGED_LEDGER=str(ledger),
                                VERIFIED_KNOWLEDGE_FILE=str(ledger)):
                self.assertCountEqual(knowledge_layer.load_typed_claims(), reviewed)
                for subject in SUBJECTS:
                    entity = subject["entity_id"]
                    expected = [r for r in reviewed if r["entity_id"] == entity]
                    by_hash = {sha256(" ".join(r["value"].split()).encode("utf-8")).hexdigest(): r for r in expected}
                    for mode in ("ON_COACH", "ON_SITE"):
                        for form in ("ARTICLE", "SPOKEN"):
                            with self.subTest(entity=entity, mode=mode, form=form):
                                result = narration_result(subject, mode, form)
                                report = result["cognition"]["guide_quality"]
                                coverage = result["cognition"]["coverage"]
                                available = [row for row in coverage if row["status"] == "AVAILABLE"]
                                self.assertGreaterEqual(len(available), 3)
                                self.assertEqual({row["topic_id"] for row in available}, set(TOPICS))
                                self.assertGreaterEqual(report["fact_count"], 3)
                                self.assertEqual(len(report["rendered_claims"]), report["fact_count"])
                                self.assertEqual((report["mode"], report["format"]), (mode, form))
                                self.assertFalse(report["accepted"])
                                self.assertEqual(report["omitted_claims"], [])
                                self.assertCountEqual([kid for row in result["knowledge_evidence"] for kid in row["claim_ids"]],
                                                      [row["knowledge_id"] for row in expected])
                                for trace in report["rendered_claims"]:
                                    source = by_hash[trace["value_sha256"]]
                                    self.assertEqual(trace["entity_id"], entity)
                                    self.assertEqual(trace["claim_ids"], [source["knowledge_id"]])
                                    self.assertIn(" ".join(source["value"].split()), result["answer"])
                                for row in [revoked, candidate] + [r for r in reviewed if r["entity_id"] != entity]:
                                    self.assertNotIn(row["value"], result["answer"])

    def test_clean_packaged_store_yields_no_evidence_or_spoken_claims(self):
        with patch.dict(os.environ, FILE_ONLY_ENV):
            seed = json.loads(Path(knowledge_layer.TYPED_SEED_FILE).read_text(encoding="utf-8"))
            self.assertEqual(seed["records"], [])
            self.assertEqual(knowledge_layer.load_typed_claims(), ())
            result = narration_result(SUBJECTS[0], "ON_SITE", "SPOKEN")
        report = result["cognition"]["guide_quality"]
        self.assertEqual(result["data_status"], "UNKNOWN")
        self.assertEqual(result["knowledge_evidence"], [])
        self.assertEqual(report["rendered_claims"], [])
        self.assertEqual(report["omitted_claims"], [])
        self.assertEqual(report["spoken_units"], 0)
        self.assertFalse(report["accepted"])
    def test_duration_omission_distinct_from_rendered(self):
        sections=[{"entity_id":"qa:site","subject":"Điểm mẫu","facet":"topic:09","label":"Lịch sử",
                   "facts":[fact(" ".join(["mẫu"]*300),"qa:long",1901),fact("Năm 1902 có dữ kiện ngắn.","qa:short",1902)]}]
        lines,r=build_guide_narrative({"duration_minutes":1},sections)
        self.assertEqual(r["rendered_claims"][0]["claim_ids"],["qa:short"])
        self.assertEqual(r["omitted_claims"][0]["claim_ids"],["qa:long"])
        self.assertNotIn("1901","\n".join(lines))
        self.assertNotIn("Năm 1902: Năm 1902","\n".join(lines))
    def test_article_distinguishes_legend(self):
        sections=[{"entity_id":"qa:site","subject":"Điểm mẫu","facet":"topic:24","label":"Giai thoại",
                   "facts":[fact("Giai thoại mẫu.","qa:legend")]}]
        lines,r=build_guide_narrative({"guide_format":"ARTICLE"},sections)
        self.assertIn("phân biệt với sự kiện lịch sử","\n".join(lines))
        self.assertEqual(r["rendered_claims"][0]["facet"],"topic:24")
        self.assertFalse(r["accepted"])
    def test_empty_trace_when_no_fact(self):
        _,r=build_guide_narrative({},[])
        self.assertEqual(r["rendered_claims"],[])
        self.assertEqual(r["omitted_claims"],[])
if __name__=="__main__":
    unittest.main()
