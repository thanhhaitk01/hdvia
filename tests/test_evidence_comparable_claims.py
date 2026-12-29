import pytest
import unittest
from datetime import datetime, timezone
from evidence_engine import EvidenceEngine


class EvidenceComparableClaimsTest(unittest.TestCase):
    def setUp(self):
        self.engine = EvidenceEngine()

    def test_unrelated_provider_payloads_do_not_inflate_weather_source_families(self):
        observations = [
            {"claim_key":"Hue|forecast","source":"open_meteo","source_family":"open_meteo",
             "claim_value":"rain_probability=70","value":{"daily":{"rain":[70]}},
             "confidence":0.86},
            {"claim_key":"Hue|forecast","source":"open_meteo_marine","source_family":"open_meteo",
             "value":{"wave_height":[0.8]},"confidence":0.9},
            {"claim_key":"Hue|forecast","source":"sunrise_sunset","source_family":"sunrise_sunset",
             "value":{"sunrise":"06:00"},"confidence":0.9},
        ]
        result = self.engine.assess(observations, "WEATHER")
        self.assertEqual(result["source_families"], 1)
        self.assertEqual(result["confidence"], 0.74)
        self.assertEqual(result["evidence_grade"], "SINGLE_FAMILY")
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["uncomparable_observation_count"], 2)

    def test_two_independent_comparable_families_can_verify(self):
        observations = [
            {"claim_key":"x","source":"wikipedia","source_family":"wikimedia",
             "claim_value":"same answer","value":"same answer","confidence":0.8},
            {"claim_key":"x","source":"unesco","source_family":"unesco",
             "claim_value":"same answer","value":"same answer","confidence":0.8},
        ]
        result = self.engine.assess(observations, "GENERAL")
        self.assertEqual(result["source_families"], 2)
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["evidence_grade"], "MULTI_FAMILY")

    def test_registered_family_cannot_be_overridden_by_observation(self):
        rows = [{"claim_key": "subject|history", "source": source,
                 "source_family": label, "claim_value": "same", "value": "same",
                 "confidence": 0.99}
                for source, label in [("wikipedia", "invented-a"),
                                      ("wikidata", "invented-b"),
                                      ("WIKIMEDIA_VI", "invented-c")]]
        result = self.engine.assess(rows, "HISTORY")
        self.assertEqual(result["source_family_names"], ["wikimedia"])
        self.assertEqual(result["source_families"], 1)
        self.assertEqual(result["status"], "CANDIDATE")

    def test_osm_derived_providers_are_one_family(self):
        rows = [{"claim_key": "subject|route", "source": source,
                 "source_family": source, "claim_value": "same", "value": "same",
                 "confidence": 0.99}
                for source in ("openstreetmap", "nominatim_osm", "osrm", "overpass_osm")]
        result = self.engine.assess(rows, "GEOGRAPHY")
        self.assertEqual(result["source_family_names"], ["osm"])
        self.assertEqual(result["status"], "CANDIDATE")

    def test_independent_registered_sources_are_not_collapsed(self):
        rows = [{"claim_key": "subject|history", "source": source,
                 "source_family": "untrusted-shared-label", "claim_value": "same",
                 "value": "same", "confidence": 0.85}
                for source in ("wikipedia", "unesco")]
        result = self.engine.assess(rows, "HISTORY")
        self.assertEqual(result["source_family_names"], ["unesco", "wikimedia"])
        self.assertEqual(result["status"], "VERIFIED")

    def test_registered_source_without_family_uses_registry_id(self):
        from source_independence_engine import SourceIndependenceEngine
        engine = SourceIndependenceEngine()
        rows = [{"source": "geonames", "source_family": label}
                for label in ("claimed-one", "claimed-two")]
        self.assertEqual(engine.assess(rows)["families"], ["geonames"])

    def test_conflicting_comparable_claims_are_not_verified(self):
        observations = [
            {"claim_key":"x","source":"wikipedia","source_family":"wikimedia",
             "claim_value":"answer a","value":"answer a","confidence":0.9},
            {"claim_key":"x","source":"unesco","source_family":"unesco",
             "claim_value":"answer b","value":"answer b","confidence":0.9},
        ]
        result = self.engine.assess(observations, "GENERAL")
        self.assertEqual(result["status"], "CONFLICT")
        self.assertEqual(result["conflicts"], 1)

    def test_uncomparable_payloads_cannot_verify_any_claim(self):
        observations = [
            {"claim_key":"x","source":"wikipedia","source_family":"wikimedia",
             "value":{"items":[1,2]},"confidence":0.99},
            {"claim_key":"x","source":"unesco","source_family":"unesco",
             "value":{"sunrise":"06:00"},"confidence":0.99},
        ]
        result = self.engine.assess(observations, "GENERAL")
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["source_families"], 0)
        self.assertEqual(result["evidence_grade"], "UNNORMALIZED_PROVIDER_PAYLOAD")


    def test_reference_only_and_scalar_mismatch_cannot_verify(self):
        a={"claim_key":"x","source":"wikipedia","value":"same","confidence":0.99}
        b={**a,"source":"unesco"}
        for override in ({"reference_only":True},{"claim_verified":False},
                         {"publication_authorized":False},
                         {"value":{"reference_only":True},"claim_value":"same"},
                         {"value":"different answer","claim_value":"same"}):
            with self.subTest(override=override):
                result=self.engine.assess([a,{**b,**override}],"HISTORY")
                self.assertNotEqual(result["status"],"VERIFIED")
                self.assertEqual(result["source_families"],1)
        result=self.engine.assess([{**a,"confidence":"invalid"},{**b,"confidence":float("nan")}],"HISTORY")
        self.assertNotEqual(result["status"],"VERIFIED")
        self.assertEqual(result["confidence"],0.12)

    def test_unknown_sources_cannot_manufacture_independence(self):
        rows = [{"claim_key":"x","source":source,"source_family":source,
                 "value":"synthetic","confidence":0.99} for source in ("unknown_a","unknown_b")]
        result = self.engine.assess(rows, "HISTORY")
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["source_families"], 0)
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["ineligible_source_observation_count"], 2)

    def test_manual_and_search_discovery_sources_require_review(self):
        rows = [{"claim_key":"x","source":source,"value":"synthetic","confidence":0.99}
                for source in ("khamphadisan","google_cse","traveltype","open_data_tourism",
                               "vietnam_tourism_platform")]
        result = self.engine.assess(rows, "HISTORY")
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["source_families"], 0)
        self.assertEqual(result["ineligible_source_observation_count"], len(rows))

    def test_ineligible_high_confidence_cannot_select_or_boost_claim(self):
        rows = [{"claim_key":"x","source":"wikipedia","value":"synthetic a","confidence":0.6},
                {"claim_key":"x","source":"unregistered","value":"synthetic b","confidence":0.99}]
        result = self.engine.assess(rows, "HISTORY")
        self.assertEqual(result["selected"]["source"], "wikipedia")
        self.assertEqual(result["confidence"], 0.6)
        self.assertEqual(result["status"], "CANDIDATE")
        self.assertEqual(result["excluded_evidence"], [rows[1]])

    def test_ineligible_provenance_is_not_promoted_with_verified_claim(self):
        rows = [{"claim_key":"x","source":source,"value":"synthetic","confidence":0.85}
                for source in ("wikipedia","unesco")]
        excluded = {"claim_key":"x","source":"unknown","value":"unreviewed",
                    "confidence":0.99,"url":"https://example.invalid/unreviewed","locator":"1"}
        result = self.engine.assess(rows + [excluded], "HISTORY")
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["source_families"], 2)
        self.assertEqual(result["evidence"], rows)
        self.assertEqual(result["excluded_evidence"], [excluded])


    def test_explicit_scope_differences_do_not_count_as_independent_evidence(self):
        common = {"claim_key":"subject|history","entity":"Same name",
                  "entity_id":"dst:a","topic_id":"topic:09","related_entity_id":"rec:a",
                  "domain":"HISTORY","valid_from":"2020-01-01","valid_to":"2030-12-31",
                  "as_of":"1950","time_scope":"period-a","confidence":0.95,
                  "value":"synthetic"}
        for field, other in (("entity_id","dst:b"),("topic_id","topic:12"),
                             ("related_entity_id","rec:b"),("domain","TOURISM"),
                             ("valid_from","2021-01-01"),("valid_to","2031-12-31"),
                             ("as_of","2000"),("time_scope","period-b"),
                             ("candidate_id","candidate:b")):
            with self.subTest(field=field):
                result = self.engine.assess([{**common,"source":"wikipedia"},
                    {**common,"source":"unesco",field:other}], "HISTORY",
                    now=datetime(2026,12,30,tzinfo=timezone.utc))
                self.assertEqual(result["status"], "CANDIDATE")
                self.assertEqual(result["source_families"], 1)
                self.assertEqual(result["out_of_scope_observation_count"], 1)

    def test_missing_scope_is_not_a_wildcard(self):
        rows = [{"claim_key":"same","entity_id":"dst:a","topic_id":"topic:09",
                 "source":"wikipedia","value":"synthetic","confidence":0.95},
                {"claim_key":"same","source":"unesco","value":"synthetic","confidence":0.95}]
        result = self.engine.assess(rows,"HISTORY")
        self.assertNotEqual(result["status"],"VERIFIED")
        self.assertEqual(result["claim_scope_count"],2)

    def test_blank_claim_keys_without_questions_cannot_verify(self):
        rows = [{"claim_key":"   ","source":source,"value":"synthetic","confidence":0.99}
                for source in ("wikipedia","unesco")]
        result = self.engine.assess(rows,"HISTORY")
        self.assertEqual(result["status"],"UNVERIFIED")
        self.assertEqual(result["evidence_grade"],"MISSING_CLAIM_SCOPE")
        self.assertEqual(result["confidence"],0)
        self.assertEqual(result["out_of_scope_observation_count"],2)

    def test_matching_scope_with_different_access_dates_still_verifies(self):
        rows = [{"claim_key":"subject|history","entity_id":"dst:a","topic_id":"topic:09",
                 "related_entity_id":"rec:a","time_scope":"period-a","domain":"HISTORY",
                 "source":source,"accessed_at":date,"value":"synthetic","confidence":0.85}
                for source,date in (("wikipedia","2026-12-10"),("unesco","2026-12-11"))]
        result = self.engine.assess(rows,"HISTORY")
        self.assertEqual(result["status"],"VERIFIED")
        self.assertEqual(result["evidence"],rows)
        self.assertEqual(result["out_of_scope_observation_count"],0)


    def test_year_unit_slot_and_geographic_scope_are_not_interchangeable(self):
        base = {"claim_key":"x","value":"same","confidence":.95}
        for field,a,b in (("event_year",1900,1950),("unit","km","m"),
                          ("scope","city","province"),("claim_slot","first","second")):
            with self.subTest(field=field):
                r=self.engine.assess([{**base,field:a,"source":"wikipedia"},
                                      {**base,field:b,"source":"unesco"}],"HISTORY")
                self.assertNotEqual(r["status"],"VERIFIED")
                self.assertEqual(r["claim_scope_count"],2)


    @pytest.mark.usefixtures("model_research_stop")
    def test_preliminary_and_final_verdict_share_one_verification_authority(self):
        from validation_brain import ValidationBrain
        from internet_acquisition_pipeline import run
        base={"claim_key":"x","value":"same","confidence":0.95,"source":"wikipedia"}
        checker=ValidationBrain()
        self.assertEqual(checker.validate_observations([base])["status"],"CANDIDATE")
        held={**base,"reference_only":True}
        self.assertEqual(checker.validate_observations([held])["status"],"UNVERIFIED")
        self.assertEqual(checker.validate_observations([{**base,"confidence":"bad"}])["confidence"],0.0)
        class Collector:
            def __init__(self,rows): self.rows=rows
            def collect(self,task,limit=5): return {"observations":self.rows,"sources":[]}
        class NoPromote:
            def promote(self,*args): raise AssertionError("Review-held task cannot publish")
        task={"entity":"Fixture","domain":"HISTORY","publication_policy":"REVIEW_REQUIRED"}
        for rows,expected in (([base],"CANDIDATE"),
                              ([held],"UNVERIFIED"),
                              ([base,{**base,"source":"unesco"}],"VERIFIED")):
            result=run(task,Collector(rows),checker,EvidenceEngine(),NoPromote())
            self.assertEqual(result["validation"]["status"],expected)
            self.assertEqual(result["evidence"]["status"],expected)
            self.assertEqual(result["validation"]["verification_stage"],"EVIDENCE_ENGINE")
            self.assertNotEqual(result["validation"]["preliminary_status"],"VERIFIED")
            self.assertFalse(result["promotion"]["promoted"])

if __name__ == "__main__":
    unittest.main()


@pytest.mark.usefixtures("model_research_stop")
def test_task_verification_excludes_wrong_subject_scope_and_expired_observations(tmp_path, monkeypatch):
    import json
    from datetime import datetime, timezone, timedelta
    from intelligence_orchestrator import IntelligenceOrchestrator
    from selfqa_feedback_loop import offline

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
    orch = IntelligenceOrchestrator(tmp_path)
    task = {"entity_id": "dst:ha-long", "entity": "Hạ Long", "domain": "WEATHER",
            "question": "Dự báo Hạ Long hôm nay?", "topic_id": "topic:28"}
    now = datetime.now(timezone.utc)
    good = {"entity_id": task["entity_id"], "domain": task["domain"],
            "topic_id": task["topic_id"], "claim_key": "forecast QA",
            "value": "Synthetic live value", "confidence": .85, "source": "open_meteo",
            "accessed_at": (now - timedelta(minutes=1)).isoformat()}
    rejected = [
        {**good, "entity_id": "dst:other", "confidence": .99},
        {**good, "topic_id": "topic:27", "confidence": .99},
        {**good, "valid_to": "2000-01-01", "confidence": .99},
    ]
    monkeypatch.setattr(orch.collector, "collect",
                        lambda *args, **kwargs: {"observations": rejected, "sources": []})
    with offline():
        result = orch.execute_research_cycle({"research": {"tasks": [task]}}, max_tasks=1)
    row, = result["collected"]
    evidence = row["internet_pipeline"]["evidence"]
    assert evidence["status"] == "UNVERIFIED"
    assert evidence["selected"] is None
    assert evidence["task_scope_rejections"] == {
        "WRONG_SUBJECT": 1, "WRONG_SCOPE": 1, "EXPIRED_OR_HISTORICAL": 1}
    assert row["evaluation"]["quality_state"] == "EVIDENCE_INCOMPLETE"
    assert result["verified_claims"] == result["promoted_claims"] == 0
    completion = orch.completion_ledger.get(task)
    assert completion["status"] == "OPEN"
    assert completion["task_scope_rejections"] == evidence["task_scope_rejections"]
    journal = [json.loads(line) for line in orch.evidence_ledger.path.read_text().splitlines()]
    assert {r["evidence_status"] for r in journal} == set(evidence["task_scope_rejections"])
    assert {r["publication_status"] for r in journal} == {"NOT_PUBLISHED"}

    eligible, discarded = EvidenceEngine.partition_task_observations(
        task, [*rejected, good], requires_live=True)
    assert eligible == [good]
    assert len(discarded) == 3


def test_live_task_partition_rejects_bad_access_times():
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    task = {"entity_id": "dst:ha-long", "domain": "WEATHER"}
    good = {"entity_id": task["entity_id"], "domain": "WEATHER",
            "accessed_at": (now - timedelta(minutes=1)).isoformat()}
    bad = [{**good, "accessed_at": None},
           {**good, "accessed_at": "invalid"},
           {**good, "accessed_at": (now + timedelta(hours=1)).isoformat()},
           {**good, "accessed_at": (now - timedelta(hours=1)).isoformat()}]
    eligible, rejected = EvidenceEngine.partition_task_observations(
        task, [good, *bad], requires_live=True)
    assert eligible == [good]
    assert {row["reason"] for row in rejected} == {
        "MISSING_ACCESS_TIME", "INVALID_ACCESS_TIME", "FUTURE_ACCESS_TIME", "STALE_ACCESS_TIME"}
    # Stable claims still use their existing validity/verification rules.
    eligible, rejected = EvidenceEngine.partition_task_observations(
        {"entity_id": task["entity_id"], "domain": "HISTORY"},
        [{"entity_id": task["entity_id"], "domain": "HISTORY"}], requires_live=False)
    assert len(eligible) == 1 and rejected == []
