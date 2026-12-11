"""Retest source-reviewed seasonal candidates through the real ledger reader.
Approval flags are simulated only inside an isolated temporary QA ledger.
No production publication, score credit, or network access is authorized.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from selfqa_feedback_loop import offline
from self_qa_loop import evaluate_case
from knowledge_recognition import recognize
from conversation_engine import ConversationIntelligenceEngine
import knowledge_layer as knowledge


class ReviewedSeasonalReplayTest(unittest.TestCase):
    def test_source_reviewed_candidates_reach_real_answer_only_in_qa(self):
        data = json.loads(Path("qa/fixtures/seasonal_scoped_review_replay.json").read_text(encoding="utf-8"))
        self.assertIs(data["publication_approved"], False)
        self.assertEqual(len(data["records"]), 4)
        facet = "topic:03/seasonal_tourism"
        env = {"VERCEL_ENV": "production", "HDVIA_PUBLISHED_COGNITION": "1",
               "HDVIA_BETA3_COGNITION_PREVIEW": "0", "HDVIA_PREVIEW_TYPED_SEED": "0",
               "HDVIA_AUTO_ENTITY_RESOLVE": "0", "HDVIA_AUTO_KNOWLEDGE_ENRICH": "0",
               "HDVIA_AI_AUTO_ENRICH": "0"}
        with tempfile.TemporaryDirectory(prefix="hdvia-seasonal-qa-") as tmp, offline(), patch.dict("os.environ", env), patch.object(knowledge, "postgres_enabled", return_value=False), patch.object(knowledge, "VERIFIED_KNOWLEDGE_FILE", Path(tmp) / "ledger.jsonl"), patch.object(knowledge, "TYPED_SEED_FILE", Path(tmp) / "empty-seed.json"):
            ledger = Path(tmp) / "ledger.jsonl"
            (Path(tmp) / "empty-seed.json").write_text('{"records":[]}', encoding="utf-8")
            rows = []
            for item in data["records"]:
                q = f"Du khách nên tham quan {item['entity']} vào thời điểm nào?"
                found = recognize(q)
                self.assertEqual([e["entity_id"] for e in found["entities"]], [item["entity_id"]])
                self.assertEqual(len({s["url"].split("/")[2] for s in item["sources"]}), 2)
                rows.append({"knowledge_id":"qa:seasonal-reviewed:" + item["entity_id"],
                             "entity_id":item["entity_id"],"entity":item["entity"],
                             "domain":"TOURISM","topic_id":facet,"question":q,
                             "value":item["value"],"scope":item["scope"],"revision":1,
                             "sources":[s["url"] for s in item["sources"]],
                             "provenance":item["sources"],"status":"CANDIDATE",
                             "publication_status":"NOT_PUBLISHED"})
            def persist(records):
                ledger.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
            def answer(row):
                return ConversationIntelligenceEngine().answer(row["question"], allow_inline_research=False)
            persist(rows)
            for row in rows:
                result = answer(row)
                self.assertEqual(result["data_status"], "UNKNOWN")
                self.assertNotIn(row["value"], result["answer"])
            # Simulated approval is confined to the temporary file, not a
            # curator decision or a published knowledge record.
            approved = [{**row,"status":"VERIFIED","publication_status":"APPROVED_FOR_PUBLICATION","revision":2} for row in rows]
            persist(rows + approved)
            for row in approved:
                with self.subTest(entity=row["entity"]):
                    result = answer(row)
                    self.assertEqual(result["data_status"], "VERIFIED")
                    self.assertIn(row["value"], result["answer"])
                    evidence = result["knowledge_evidence"]
                    self.assertTrue(any(e.get("claim_ids") == [row["knowledge_id"]] and e.get("entity_id") == row["entity_id"] and set(e.get("source_urls", [])) == set(row["sources"]) for e in evidence))
                    self.assertTrue(evaluate_case(row["question"], "TOURISM", result)["ok"])
            # No candidate about one destination may answer another destination.
            other = ConversationIntelligenceEngine().answer(
                "Du khách nên tham quan Đà Nẵng vào thời điểm nào?",
                allow_inline_research=False)
            self.assertEqual(other["data_status"], "UNKNOWN")
            for row in approved:
                self.assertNotIn(row["value"], other["answer"])
            persist(rows + approved + [{"knowledge_id":r["knowledge_id"],"revision":3,"status":"REVOKED"} for r in approved])
            for row in rows:
                self.assertEqual(answer(row)["data_status"], "UNKNOWN")
            print("QA_SCOPED_SEASONAL_REPLAY 4/4; simulated approval only; production writes 0; formal score delta 0")
