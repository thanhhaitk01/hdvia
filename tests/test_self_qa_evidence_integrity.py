import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import self_qa_engine as qa


def valid_weather_record():
    return {
        "knowledge_id":"k:weather-hue","domain":"WEATHER","entity":"Huế",
        "question":"Dự báo 7 ngày Huế","value":{"daily":{"time":["2026-12-05"]}},
        "status":"VERIFIED","confidence":0.74,"evidence_grade":"SINGLE_FAMILY",
        "sources":["open_meteo","sunrise_sunset"],
        "source_families":["open_meteo"],
        "provenance":[
            {"source":"open_meteo","claim_value":"forecast-hash","value":"forecast"},
            {"source":"sunrise_sunset","value":{"sunrise":"06:00"}},
        ],
    }


class EvidenceSelfQATest(unittest.TestCase):
    def test_accepts_one_family_weather_record_with_correct_provenance(self):
        result=qa.validate_knowledge(valid_weather_record())
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["actual_source_families"], ["open_meteo"])

    def test_rejects_inflated_source_family_and_confidence(self):
        row=valid_weather_record()
        row["source_families"]=["open_meteo","sunrise_sunset"]
        row["evidence_grade"]="MULTI_FAMILY"
        row["confidence"]=0.85
        result=qa.validate_knowledge(row)
        self.assertFalse(result["passed"])
        self.assertIn("source_families_must_match_comparable_provenance", result["missing"])
        self.assertIn("single_family_confidence_cap", result["missing"])

    def test_rejects_verified_record_without_comparable_provenance(self):
        row=valid_weather_record()
        row["provenance"]=[{"source":"open_meteo","value":{"daily":[1,2,3]}}]
        row["source_families"]=["open_meteo"]
        result=qa.validate_knowledge(row)
        self.assertFalse(result["passed"])
        self.assertIn("comparable_provenance_required", result["missing"])

    def test_research_memory_uses_its_own_nested_schema(self):
        row={"memory_id":"rm:1","question":"Q","domain":"WEATHER","decision":"DONE",
             "observed_at":"2026-12-05T00:00:00Z","source_stats":{"source_count":1,"status":"VERIFIED"}}
        self.assertTrue(qa.validate_research_memory(row)["passed"])

    def test_missing_knowledge_store_warns_in_code_only_qa(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            original=qa.ROOT
            qa.ROOT=root
            try:
                result=qa.audit_jsonl(root/"data"/"warehouse"/"validated_knowledge.jsonl",
                                      qa.validate_knowledge,required=False,min_records=0)
            finally:
                qa.ROOT=original
        self.assertIsNone(result["passed"])
        self.assertEqual(result["warning"],"store_not_materialized_in_repository")


    def test_candidate_workflow_audits_evidence_without_a_published_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = root / "data/warehouse/research_evidence_candidates.jsonl"
            evidence.parent.mkdir(parents=True)
            run = root / "data/acquisition/autonomous_learning_loop.json"
            run.parent.mkdir(parents=True)
            run.write_text('{"ok": true, "execution": {"ok": true, "stopped": false, "promoted_claims": 0}}')
            evidence.write_text('{"evidence_id":"evc:fixture","source":"fixture","publication_status":"NOT_PUBLISHED"}\n')
            with patch.object(qa, "ROOT", root), patch.object(qa, "REPORT", root / "report.json"), \
                 patch.dict(qa.os.environ, {"HDVIA_LEARNING_CANDIDATE_ONLY": "1"}):
                self.assertTrue(qa.run()["passed"])
                run.write_text(run.read_text().replace('"stopped": false', '"stopped": true'))
                self.assertFalse(qa.run()["passed"])
                run.write_text(run.read_text().replace('"stopped": true', '"stopped": false'))
                evidence.write_text(evidence.read_text().replace("NOT_PUBLISHED", "VERIFIED"))
                self.assertFalse(qa.run()["passed"])


if __name__ == "__main__":
    unittest.main()
