import unittest
import pytest
from collections import Counter
from province_data import PROVINCE_CATALOG_CURRENT
from knowledge_recognition import taxonomy, deep_facets
from selfqa_feedback_loop import offline
from qa.national_research_scope import build_scope


@pytest.fixture
def local_catalog(request, tmp_path, synthetic_commune_catalog):
    request.instance.root = tmp_path
    request.instance.communes = synthetic_commune_catalog


class NationalResearchScopeTests(unittest.TestCase):
    def test_full_inventory_is_balanced_and_held(self):
        with offline():
            result = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
        self.assertEqual(result["scope_cells"], 10404)
        self.assertEqual(set(Counter(r["province_code"] for r in result["rows"]).values()), {306})
        self.assertEqual(set(Counter(r["topic_id"] for r in result["rows"]).values()), {34})
        self.assertEqual(result["external_calls"], 0)
        self.assertEqual(result["verified"], 0)
        self.assertEqual(result["score_delta"], 0)
        self.assertTrue(all(not r["source_read_authorized"] and not r["publication_authorized"]
                            and r["applicability"] == "NOT_ESTABLISHED" for r in result["rows"]))
        self.assertEqual(result["rows"], build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(),
                         deep_facets(), target="b"*40)["rows"])

    def test_missing_province_cannot_pass(self):
        bad = {**PROVINCE_CATALOG_CURRENT, "provinces": PROVINCE_CATALOG_CURRENT["provinces"][:-1]}
        with self.assertRaises(ValueError):
            build_scope(bad, taxonomy(), deep_facets(), target="a"*40)


    def test_routing_covers_every_cell_and_balances_provinces(self):
        from qa.national_research_scope import route_scope
        with offline():
            scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
            routed = route_scope(scope, cycle=0)
            next_batch = route_scope(scope, cycle=1)
        from qa.knowledge_coverage_diagnostic import rotation_sample
        from research_brain import task_identity
        for cycle, batch in ((0, routed), (1, next_batch)):
            expected = {r["scope_id"]:r for r in rotation_sample(scope, cycle)}
            self.assertEqual({p["question_id"] for p in batch["plans"]}, set(expected))
            for p in batch["plans"]:
                row = expected[p["question_id"]]
                self.assertEqual(p["national_scope_id"], row["scope_id"])
                self.assertEqual(p["required_claim_scopes"], [
                    {"entity_id":row["entity_id"],"topic_id":row["topic_id"]}])
                self.assertEqual(p["task_id"], task_identity(p))
                self.assertEqual((p["entity_id"],p["topic_id"],p["domain"],p["question"]),
                                 (row["entity_id"],row["topic_id"],row["domain"],row["question"]))
                self.assertTrue(p["review_only"])
                self.assertFalse(p["source_read_authorized"])
        self.assertEqual(routed["routed_cells"], 10404)
        self.assertEqual(routed["selected_cases"], 34)
        self.assertEqual(routed["selected_provinces"], 34)
        self.assertEqual(routed["external_calls"], 0)
        self.assertEqual(routed["executed_research"], 0)
        self.assertTrue(all(not p["execution_authorized"] and not p["publication_authorized"]
                            for p in routed["plans"]))
        self.assertTrue({p["question_id"] for p in routed["plans"]}.isdisjoint(
                        {p["question_id"] for p in next_batch["plans"]}))

    def test_audit_does_not_inherit_parent_or_revoked_claims(self):
        from qa.national_research_scope import audit_existing_knowledge
        row = {"scope_id": "scope", "entity_id": "adm:01", "subject": "Thành phố Hà Nội",
               "topic_id": "topic:09/historical_settlement"}
        routing = {"target_sha": "a"*40, "rows": [row],
                   "publication_authorized": False, "executed_research": 0}
        recognition = lambda _: {"entities": [{"entity_id": "adm:01"}]}
        claim = {"knowledge_id": "k:1", "status": "VERIFIED", "revision": 1,
                 "entity_id": "adm:01", "topic_id": row["topic_id"],
                 "sources": ["https://example.org/history"],
                 "provenance": [{"source": "publisher", "locator": "section 1",
                                  "url": "https://example.org/history"}]}
        def state(claims, recog=recognition):
            return audit_existing_knowledge(routing, claims, recog)["rows"][0]["state"]
        self.assertEqual(state([claim]), "REVIEW_EXISTING_EXACT_CLAIMS")
        self.assertEqual(state([{**claim, "topic_id": "topic:09"}]), "NEEDS_RESEARCH")
        self.assertEqual(state([{**claim, "entity_id": "dst:ha-noi"}]), "NEEDS_RESEARCH")
        self.assertEqual(state([claim, {**claim, "revision": 2, "status": "REVOKED"}]), "NEEDS_RESEARCH")
        self.assertEqual(state([claim], lambda _: {"entities": []}), "HOLD_IDENTITY_REVIEW")

    def test_stage_batch_reopens_without_claims(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from qa.national_research_scope import audit_existing_knowledge, stage_review_batch, route_scope
        with offline(), TemporaryDirectory() as temp:
            scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
            routed = route_scope(scope, cycle=0)
            audit = audit_existing_knowledge(routed, [], lambda _: {"entities": []})
            staged = stage_review_batch(routed, audit, Path(temp))
        self.assertEqual(staged["staged_tasks"], 34)
        self.assertEqual(staged["reloaded_tasks"], 34)
        self.assertEqual(staged["duplicate_tasks"], 0)
        self.assertEqual(staged["executed_research"], 0)

    def test_legacy_leads_never_grant_province_coverage(self):
        from qa.national_research_scope import legacy_review_inventory
        catalog = {"provinces": [
            {"code": "48", "name": "Thành phố Đà Nẵng", "formed_from": ["Quảng Nam"],
             "tourism_hubs": ["Hội An", "Điểm trùng"]},
            {"code": "01", "name": "Thành phố Hà Nội", "tourism_hubs": ["Điểm trùng"]}]}
        base = {"status": "VERIFIED", "topic_id": "topic:09"}
        claims = [{**base, "knowledge_id": "a", "entity_id": "dst:hoi-an", "entity": "Hội An"},
                  {**base, "knowledge_id": "b", "entity_id": "dst:unknown", "entity": "Điểm trùng"},
                  {**base, "knowledge_id": "c", "entity_id": "adm:48", "entity": "Thành phố Đà Nẵng"},
                  {**base, "knowledge_id": "d", "entity_id": "dst:old", "entity": "Quảng Nam"},
                  {**base, "knowledge_id": "d", "entity_id": "dst:old", "entity": "Quảng Nam", "status": "REVOKED"}]
        result = legacy_review_inventory(claims, catalog)
        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual(result["rows"][0]["candidate_parent_admin_ids"], ["adm:48"])
        self.assertEqual(result["rows"][1]["state"], "HOLD_AMBIGUOUS_PARENT")
        self.assertTrue(all(not r["coverage_credit"] and not r["identity_equivalence_approved"]
                            for r in result["rows"]))

    @pytest.mark.usefixtures("model_research_stop")
    def test_held_national_task_cannot_enter_executor(self):
        from intelligence_orchestrator import IntelligenceOrchestrator
        from types import SimpleNamespace
        from unittest.mock import Mock
        obj = IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
        obj.completion_ledger = Mock()
        obj.memory = SimpleNamespace(data={}, source_review_queue=lambda tasks: {})
        task = {"task_id": "r:test", "question_id": "national:test",
                "execution_authorized": False, "source_read_authorized": False}
        result = obj.execute_research_cycle({"research": {"tasks": [task]}})
        self.assertEqual(result["executed_tasks"], 0)
        self.assertEqual(result["skipped_held_tasks"], 1)
        obj.completion_ledger.is_completed.assert_not_called()

    def test_answer_audit_matches_actual_loader(self):
        from qa.national_research_scope import load_answer_inventory
        with offline():
            public, combined, inventory = load_answer_inventory()
        self.assertTrue(public)
        self.assertGreaterEqual(len(combined), len(public))
        self.assertEqual(inventory["answer_visible_claims"], len(public))
        self.assertFalse(inventory["preview_seed"])

    def test_dated_admin_candidates_are_held_and_replayable(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from province_data import load_provinces_2025
        from qa.national_research_scope import stage_admin_candidates
        fixture = json.loads(Path("qa/fixtures/national_admin_resolution_2025_candidates.json").read_text(encoding="utf-8"))
        with offline(), TemporaryDirectory() as tmp:
            result = stage_admin_candidates(fixture, load_provinces_2025(), Path(tmp))
        self.assertEqual(result["staged_candidates"], 34)
        self.assertEqual(result["replay_skipped"], 34)
        self.assertEqual(result["merged"], 23)
        self.assertEqual(result["published"], 0)
        self.assertEqual(result["score_delta"], 0)
        bad = {**fixture, "publication_authorized": True}
        with offline(), TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            stage_admin_candidates(bad, load_provinces_2025(), Path(tmp))

    @pytest.mark.usefixtures("local_catalog")
    def test_local_scope_covers_every_unit_and_topic_without_authority(self):
        from qa.national_research_scope import local_scope_inventory
        communes=self.communes
        with offline():
            a=local_scope_inventory(PROVINCE_CATALOG_CURRENT,communes,taxonomy(),deep_facets(),target="a"*40)
            b=local_scope_inventory(PROVINCE_CATALOG_CURRENT,communes,taxonomy(),deep_facets(),target="b"*40,cycle=1)
        self.assertEqual(a["local_unit_count"],3321)
        self.assertEqual(a["local_scope_cells"],3321*306)
        self.assertEqual(a["combined_scope_cells"],3355*306)
        self.assertEqual(a["unit_type_counts"],{"xã":2599,"phường":709,"đặc khu":13})
        self.assertEqual(len(a["groups"]),34)
        self.assertEqual(sum(g["scope_cells"] for g in a["groups"]),3321*306)
        self.assertEqual(len({u["entity_id"] for g in a["groups"] for u in g["units"]}),3321)
        self.assertEqual(len(a["plans"]),34)
        self.assertTrue(all(p["review_only"] and not p["execution_authorized"] and not p["publication_authorized"] for p in a["plans"]))
        self.assertTrue({p["question_id"] for p in a["plans"]}.isdisjoint({p["question_id"] for p in b["plans"]}))
        self.assertEqual(a["executed_research"],0)
        bad={**communes,"units":communes["units"][:-1]}
        with self.assertRaises(ValueError):
            local_scope_inventory(PROVINCE_CATALOG_CURRENT,bad,taxonomy(),deep_facets(),target="a"*40)

    def test_national_scope_policy_applies_beyond_admin_and_selfqa(self):
        import json
        from pathlib import Path
        policy=json.loads(Path("data/acquisition/autonomous_research_policy_v1.json").read_text(encoding="utf-8"))
        scope=policy["geographic_scope"]
        self.assertEqual(scope["applies_to"],"EVERY_RESEARCH_DOMAIN_AND_DEPTH_LEVEL")
        self.assertEqual(scope["topic_coverage"],"ALL_40_PARENT_TOPICS_AND_266_FACETS")
        self.assertEqual(set(scope["levels"]),{"province","commune","ward","special_zone"})
        self.assertTrue({"islands_and_archipelagos","coastal_and_marine_areas","border_regions",
                         "interprovincial_regions_and_routes","tourism_sites_and_local_communities"}
                        <=set(scope["geographic_contexts"]))
        self.assertEqual(scope["benchmark_policy"],"SELFQA_IS_A_SAMPLE_NOT_A_COVERAGE_BOUNDARY")
        self.assertTrue(scope["inventory_only"])
        self.assertTrue(policy["publication_gate"]["curator_approval_required"])

    @pytest.mark.usefixtures("local_catalog")
    def test_local_review_batch_reloads_exact_held_tasks(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from qa.national_research_scope import local_scope_inventory,stage_local_review_batch
        communes=self.communes
        with offline():
            local=local_scope_inventory(PROVINCE_CATALOG_CURRENT,communes,taxonomy(),deep_facets(),target="a"*40)
            with TemporaryDirectory() as tmp:
                result=stage_local_review_batch(local,Path(tmp))
            self.assertEqual(result["staged_tasks"],34)
            self.assertEqual(result["reloaded_tasks"],34)
            self.assertEqual(result["duplicate_tasks"],0)
            self.assertEqual(result["executed_research"],0)
            self.assertTrue(all(t["review_only"] and not t["execution_authorized"] and not t["publication_authorized"]
                                for t in result["task_states"]))
            for change in ({"source_read_authorized":True},{"entity_id":"adm:99999"},{"question":"Wrong scope"}):
                bad={**local,"plans":[{**local["plans"][0],**change},*local["plans"][1:]]}
                with TemporaryDirectory() as tmp,self.assertRaises(ValueError):
                    stage_local_review_batch(bad,Path(tmp))

    @pytest.mark.usefixtures("local_catalog")
    def test_geographic_inventory_keeps_admin_and_recognition_ids_distinct(self):
        from qa.national_research_scope import local_scope_inventory,audit_geographic_identity_inventory
        from knowledge_recognition import build_index
        communes=self.communes
        import json
        from unittest.mock import patch
        catalog = self.root / "data/warehouse/commune_catalog_2026.json"
        catalog.parent.mkdir(parents=True)
        catalog.write_text(json.dumps(communes), encoding="utf-8")
        poi={"candidates":[{"candidate_id":"qa:poi","canonical_name_candidate":"QA landmark"}]}
        with offline(), patch("knowledge_recognition.ROOT", self.root):
            local=local_scope_inventory(PROVINCE_CATALOG_CURRENT,communes,taxonomy(),deep_facets(),target="a"*40)
            build_index.cache_clear()
            try:
                index,_=build_index()
            finally:
                build_index.cache_clear()
            result=audit_geographic_identity_inventory(local,index[False],poi["candidates"])
        self.assertEqual(result["local_link_states"],{"HOLD_OFFICIAL_RECONCILIATION":3321})
        self.assertEqual(result["local_link_count"],3321)
        self.assertEqual(result["poi_candidate_count"],len(poi["candidates"]))
        self.assertGreater(result["recognized_non_admin_count"],0)
        self.assertTrue(all(r["admin_entity_id"]!=r["recognition_entity_id"]
                            and not r["identity_equivalence_approved"] for r in result["local_links"]))
        self.assertFalse(result["complete_territorial_census"])
        self.assertEqual(result["executed_research"],0)
        missing=audit_geographic_identity_inventory(local,{},[])
        self.assertEqual(missing["local_link_states"],{"HOLD_RECOGNITION_SCOPE_MISMATCH":3321})

    def test_official_poi_source_links_preserve_exact_candidate_and_hold(self):
        import json
        from pathlib import Path
        from qa.national_research_scope import audit_official_poi_source_links
        root=Path("data/warehouse")
        poi=json.loads((root/"poi_name_candidates_v1.json").read_text(encoding="utf-8"))
        batches={f"official_source_batch_{i:03d}":json.loads(
            (root/f"poi_name_candidates_official_sources_batch_{i:03d}.json").read_text(encoding="utf-8"))
            for i in (1,2)}
        result=audit_official_poi_source_links(poi["candidates"],batches)
        self.assertEqual(result["observations"],148)
        self.assertTrue(all(not r["publication_authorized"] and not r["read_authorized"]
                            and not r["identity_verified"] for r in result["rows"]))
        self.assertGreater(result["state_counts"].get("REVIEW_RETAINED_SOURCE_POINTER",0),0)
        missing=audit_official_poi_source_links([],batches)
        self.assertEqual(missing["state_counts"],{"HOLD_SOURCE_LINK_MISMATCH":148})
        self.assertEqual(result["verified"],0)

    def test_retained_name_observations_account_for_all_batches_without_merging(self):
        import json
        from pathlib import Path
        from qa.national_research_scope import audit_retained_name_observations
        root=Path("data/warehouse")
        candidates=json.loads((root/"poi_name_candidates_v1.json").read_text(encoding="utf-8"))["candidates"]
        batches={f"batch_{i:03d}":json.loads(
            (root/f"poi_name_source_observations_batch_{i:03d}.json").read_text(encoding="utf-8"))
            for i in range(3,11)}
        result=audit_retained_name_observations(candidates,batches)
        self.assertEqual(result["observations"],968)
        self.assertEqual(result["batch_count"],8)
        self.assertEqual(sum(result["state_counts"].values()),968)
        self.assertTrue(all(not r["identity_verified"] and not r["read_authorized"]
                            and not r["publication_authorized"] for r in result["rows"]))
        self.assertEqual(result["new_canonical_entities"],0)
        self.assertEqual(audit_retained_name_observations([],batches)["state_counts"],
                         {"HOLD_NEW_NAME_DISCOVERY":968})
        first=batches["batch_003"]["observations"][0]
        duplicate={"observation_count":2,"observations":[first,first]}
        with self.assertRaises(ValueError):
            audit_retained_name_observations(candidates,{"test":duplicate})

    def test_unlinked_intake_is_complete_and_held(self):
        import json
        from pathlib import Path
        from qa.national_research_scope import audit_retained_name_observations,validate_unlinked_observation_queue
        root=Path("data/warehouse")
        candidates=json.loads((root/"poi_name_candidates_v1.json").read_text(encoding="utf-8"))["candidates"]
        batches={f"batch_{i:03d}":json.loads((root/f"poi_name_source_observations_batch_{i:03d}.json").read_text(encoding="utf-8"))
                 for i in range(3,11)}
        queue=json.loads((root/"poi_unlinked_observation_review_v1.json").read_text(encoding="utf-8"))
        review=audit_retained_name_observations(candidates,batches)
        result=validate_unlinked_observation_queue(review,queue)
        self.assertEqual(result["observations"],review["state_counts"]["HOLD_NEW_NAME_DISCOVERY"])
        self.assertEqual(result["new_canonical_entities"],0)
        with self.assertRaises(ValueError):
            validate_unlinked_observation_queue(review,{**queue,"rows":queue["rows"][:-1]})
        bad={**queue,"rows":[{**queue["rows"][0],"publication_authorized":True},*queue["rows"][1:]]}
        with self.assertRaises(ValueError):
            validate_unlinked_observation_queue(review,bad)

    def test_matched_name_source_tasks_are_exact_held_and_replayable(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from qa.national_research_scope import audit_retained_name_observations,stage_name_source_review
        root=Path("data/warehouse")
        candidates=json.loads((root/"poi_name_candidates_v1.json").read_text(encoding="utf-8"))["candidates"]
        batches={f"batch_{i:03d}":json.loads((root/f"poi_name_source_observations_batch_{i:03d}.json").read_text(encoding="utf-8"))
                 for i in range(3,11)}
        with offline():
            review=audit_retained_name_observations(candidates,batches)
            with TemporaryDirectory() as tmp:
                result=stage_name_source_review(review,Path(tmp))
            self.assertEqual(result["staged_tasks"],140)
            self.assertEqual(result["reloaded_tasks"],140)
            self.assertEqual(result["duplicate_tasks"],0)
            self.assertTrue(all(t["review_only"] and not t["source_read_authorized"]
                                and not t["execution_authorized"] and not t["publication_authorized"]
                                and "entity_id" not in t for t in result["task_states"]))
            idx=next(i for i,r in enumerate(review["rows"]) if r["state"]=="HOLD_NAME_MATCH_WITHOUT_SOURCE_BINDING")
            bad={**review,"rows":[{**r,"identity_verified":True} if i==idx else r
                                    for i,r in enumerate(review["rows"])]}
            with TemporaryDirectory() as tmp,self.assertRaises(ValueError):
                stage_name_source_review(bad,Path(tmp))

    @pytest.mark.usefixtures("model_research_stop")
    def test_all_review_only_tasks_are_blocked_before_provider_access(self):
        from intelligence_orchestrator import IntelligenceOrchestrator
        from types import SimpleNamespace
        from unittest.mock import Mock
        obj=IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
        obj.completion_ledger=Mock()
        obj.memory=SimpleNamespace(data={},source_review_queue=lambda tasks:{})
        tasks=[{"task_id":"r:review","review_only":True},
               {"task_id":"r:no-source","source_read_authorized":False},
               {"task_id":"r:no-execute","execution_authorized":False}]
        result=obj.execute_research_cycle({"research":{"tasks":tasks}},max_tasks=3)
        self.assertEqual(result["skipped_held_tasks"],3)
        self.assertEqual(result["executed_tasks"],0)
        obj.completion_ledger.is_completed.assert_not_called()

if __name__ == "__main__":
    unittest.main()
