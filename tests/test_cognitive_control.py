import unittest
from cognitive_control import plan, review, validate_model_plan, attach, model_review
from unittest.mock import Mock, patch
import os
import json

class CognitiveControlTests(unittest.TestCase):
    def test_compound_request_keeps_both_dimensions(self):
        p = plan("Thời tiết và khoảng cách ngày 2", "WEATHER", ["ROUTE", "WEATHER"], [{"name": "Huế"}])
        self.assertEqual(p["day_refs"], [2])
        a = review(p, {"weather": {"Huế": [{"date": "2027-01-02", "rain": 0}]},
                       "days": [{"day": 2, "date": "2027-01-02", "places": ["Huế"]}],
                       "places": [{"name": "Huế"}], "answer": "Dự báo"})
        self.assertEqual(a["coverage_present"], ["weather"])
        self.assertEqual(a["coverage_unknown"], ["route"])
        self.assertFalse(a["verified_truth"])

    def test_unknown_not_verified(self):
        p = plan("Lịch sử Huế", "HISTORY", [], [{"name": "Huế"}])
        a = review(p, {"answer": "Chưa có đủ thông tin", "data_status": "CANDIDATE",
                       "knowledge_evidence": [{"status": "CANDIDATE", "source": "web", "fact": "x", "claim_key": "HISTORY"}]})
        self.assertEqual(a["status"], "NEEDS_REVIEW")
        self.assertEqual(a["missing_subject_count"], 1)

    def test_verified_evidence_coverage_not_truth(self):
        p = plan("Lịch sử Huế", "HISTORY", [], [{"name": "Huế"}])
        a = review(p, {"answer": "Thông tin", "places": [{"name": "Huế"}],
                       "knowledge_evidence": [{"status": "VERIFIED", "subject": "Huế", "source": "catalog", "fact": "x", "claim_key": "HISTORY"}]})
        self.assertEqual(a["status"], "COVERAGE_PRESENT")
        self.assertFalse(a["verified_truth"])

    def test_model_cannot_add_tools_or_dimensions(self):
        p = plan("Huế", "HISTORY", ["FOOD"], [])
        self.assertIsNone(validate_model_plan({"order": ["history", "price"], "clarify": False}, p))
        self.assertIsNone(validate_model_plan({"order": ["history", "food"], "clarify": False, "tool": "write"}, p))
        self.assertEqual(validate_model_plan('{"order":["food","history"],"clarify":false}', p)["status"], "ADVISORY_ONLY")

    def test_attach_does_not_mutate_answer(self):
        result = {"answer": "Giữ nguyên", "days": [{"day": 1}]}
        cns = attach({}, "Tour 1 ngày", "ITINERARY", [], [], result)
        self.assertEqual(result["answer"], "Giữ nguyên")
        self.assertEqual(cns["cognitive_control"]["provider_calls"], 0)

    def test_empty_weather_and_unknown_route_are_not_coverage(self):
        p = plan("Thời tiết và tuyến", "WEATHER", ["ROUTE"], [{"name": "Huế"}])
        a = review(p, {"weather": {"Huế": [{"rain": None, "code": -1}]},
                       "days": [{"distance_km": None, "routing_confidence": "UNKNOWN"}],
                       "places": [{"name": "Huế"}], "answer": "Dự báo"})
        self.assertEqual(a["coverage_unknown"], ["weather", "route"])

    def test_evidence_for_wrong_subject_does_not_cover_request(self):
        p = plan("Lịch sử Huế và Hội An", "HISTORY", [], [{"name":"Huế"},{"name":"Hội An"}])
        a = review(p, {"places": [{"name":"Huế"},{"name":"Hội An"}], "answer":"Thông tin",
                      "knowledge_evidence":[{"status":"VERIFIED","source":"catalog",
                      "subject":"Huế","claim_key":"HISTORY","fact":"x"}]})
        self.assertEqual(a["coverage_unknown"], ["history"])

    def test_production_never_calls_preview_model(self):
        gateway = Mock()
        with patch.dict(os.environ, {"VERCEL_ENV":"production","HDVIA_COGNITIVE_PREVIEW":"1",
                                      "HDVIA_COGNITIVE_BUDGET_APPROVED":"1","HDVIA_COGNITIVE_PROVIDER":"gemini"}, clear=True):
            self.assertEqual(model_review(gateway, {"coverage_unknown":["history"]})["status"], "DISABLED")
        gateway.ask_cognitive.assert_not_called()

    def test_preview_requires_budget_approval(self):
        gateway = Mock()
        with patch.dict(os.environ, {"VERCEL_ENV":"preview","HDVIA_COGNITIVE_PREVIEW":"1",
                                      "HDVIA_COGNITIVE_PROVIDER":"gemini"}, clear=True):
            self.assertEqual(model_review(gateway, {"coverage_unknown":["history"]})["provider_calls"], 0)
        gateway.ask_cognitive.assert_not_called()

    def test_preview_sends_only_allowlisted_metadata_and_rejects_bad_output(self):
        gateway = Mock()
        gateway.ask_cognitive.return_value = {"ok":True,"attempted":True,
                                            "text":'{"order":["history"],"clarify":true}'}
        env = {"VERCEL_ENV":"preview","HDVIA_COGNITIVE_PREVIEW":"1",
               "HDVIA_COGNITIVE_BUDGET_APPROVED":"1","HDVIA_COGNITIVE_PROVIDER":"gemini"}
        with patch.dict(os.environ, env, clear=True):
            result = model_review(gateway, {"coverage_unknown":["history"],"query":"private",
                                            "subjects":["private"],"evidence":"private"})
            self.assertEqual(result["status"], "ADVISORY_ONLY")
            prompt = json.loads(gateway.ask_cognitive.call_args.args[0])
            self.assertEqual(set(prompt), {"missing_dimensions","missing_subject_count","explicit_gap"})
            self.assertNotIn("private", str(prompt))
            gateway.ask_cognitive.return_value["text"] = '{"order":["history"],"clarify":true,"fact":"fake"}'
            self.assertEqual(model_review(gateway, {"coverage_unknown":["history"]})["status"], "REJECTED")

    def test_all_declared_routing_families_are_recognized(self):
        import ast
        from pathlib import Path
        tree = ast.parse((Path(__file__).resolve().parents[1] / "conversation_engine.py").read_text(encoding="utf-8"))
        scope = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "_answer_scope")
        mapping = next(node for node in ast.walk(scope) if isinstance(node, ast.Dict) and any(
            isinstance(k, ast.Constant) and k.value == "WEATHER" for k in node.keys))
        families = {k.value for k in mapping.keys if isinstance(k, ast.Constant)}
        self.assertGreaterEqual(len(families), 34)
        for family in families | {"GENERAL_QA", "SOVEREIGNTY", "KNOWLEDGE_GAP"}:
            with self.subTest(family=family):
                p = plan("", family, [], [])
                self.assertTrue(p["primary"])
                self.assertEqual(p["unmapped_intent_count"], 0)
                self.assertIn(p["primary"], p["requested"])

    def test_compound_service_does_not_drop_requested_dimensions(self):
        p = plan("Khách sạn và vận chuyển", "SERVICE", ["ACCOMMODATION", "TRANSPORT"], [{"name":"Huế"}])
        a = review(p, {"answer":"Thông tin lưu trú", "places":[{"name":"Huế"}],
                       "knowledge_evidence":[{"status":"VERIFIED","subject":"Huế","claim_key":"ACCOMMODATION",
                                              "source":"catalog","fact":"Thông tin lưu trú"}]})
        self.assertEqual(a["coverage_present"], ["accommodation"])
        self.assertEqual(a["coverage_unknown"], ["service", "transport"])

    def test_current_events_not_equivalent_to_generic_status(self):
        p = plan("Lễ hội sắp tới", "CURRENT_EVENTS", ["CURRENT_STATUS"], [])
        self.assertEqual(p["requested"], ["current_events", "current"])

    def test_unmapped_request_never_passes_silently(self):
        p = plan("Yêu cầu mới", "NEW_INTENT", [], [])
        a = review(p, {"answer":"Thông tin", "query_contract":{"requested_dimensions":["NEW_FACET"]}})
        self.assertEqual(a["status"], "NEEDS_REVIEW")
        self.assertEqual(a["unmapped_intent_count"], 2)

    def test_unknown_source_and_unverified_media_do_not_count(self):
        p = plan("Hình ảnh Huế", "MEDIA", [], [{"name":"Huế"}])
        a = review(p, {"answer":"Hình ảnh", "places":[{"name":"Huế"}], "media":[{"url":"example"}],
                       "knowledge_evidence":[{"status":"VERIFIED","subject":"Huế","claim_key":"MEDIA",
                                              "source":"UNKNOWN","fact":"Ảnh"}]})
        self.assertEqual(a["coverage_unknown"], ["media"])

if __name__ == "__main__":
    unittest.main()


def test_same_name_distinct_entities_cannot_share_evidence_or_coverage():
    from cognitive_control import plan,review,attach
    from deep_intelligence_review import mapped_typed_coverage
    places=[{"name":"Điểm mẫu","entity_id":"qa:a"},{"name":"Điểm mẫu","entity_id":"qa:b"}]
    baseline=plan("Lịch sử Điểm mẫu","HISTORY",[],places)
    evidence={"status":"VERIFIED","subject":"Điểm mẫu","entity_id":"qa:a",
              "source":"QA fixture","fact":"Synthetic statement","claim_key":"HISTORY"}
    result={"places":places,"answer":"Synthetic response","data_status":"VERIFIED",
            "knowledge_evidence":[evidence]}
    audit=review(baseline,result)
    assert audit["coverage_unknown"]==["history"]
    assert review(baseline,{**result,"places":places[:1]})["missing_subject_count"]==1
    assert review(baseline,{**result,"knowledge_evidence":[evidence,{**evidence,"entity_id":"qa:b"}]})["coverage_present"]==["history"]
    assert review(baseline,{**result,"knowledge_evidence":[{k:v for k,v in evidence.items() if k!="entity_id"}]})["coverage_unknown"]==["history"]
    typed={"matrix":[{"entity_id":"qa:a","topic_id":"topic:09","state":"TRACEABLE"}]}
    assert mapped_typed_coverage(typed,result,["history"],baseline["subjects"],
                                 subject_scopes=baseline["subject_scopes"])==[]
    typed["matrix"].append({"entity_id":"qa:b","topic_id":"topic:09","state":"TRACEABLE"})
    assert mapped_typed_coverage(typed,result,["history"],baseline["subjects"],
                                 subject_scopes=baseline["subject_scopes"])==["history"]


def test_guide_scenario_matches_complete_tokens_and_accentless_request():
    from cognitive_control import plan,review
    a=plan("Điều chỉnh lịch trình nếu mưa cho khách lớn tuổi, ăn chay","ITINERARY",[],[])
    b=plan("Dieu chinh lich trinh neu mua cho khach lon tuoi, an chay","ITINERARY",[],[])
    assert a["scenario_requirements"]==b["scenario_requirements"]==["weather","accessibility","food"]
    assert plan("Điều chỉnh lịch trình món chay","ITINERARY",[],[])["scenario_requirements"]==[]
    for value,unknown in ((-1,False),(10,True)):
        route={"answer":"Synthetic route","days":[{"distance_km":value,"routing_confidence":"ESTIMATE","interday_transfer_unknown":unknown}]}
        assert review(plan("Tuyến mẫu","ROUTE",[],[]),route)["coverage_unknown"]==["route"]


def test_guide_delivery_contract_checks_mode_duration_and_rendered_facets():
    from cognitive_control import attach
    from guide_structure import guide_delivery_review
    query="Thuyết minh trên xe 5 phút"
    report={"mode":"ON_COACH","format":"SPOKEN","requested_facets":2,
            "supported_facets":2,"spoken_facets":2,"fact_count":2,"duration_fit":True}
    result={"answer":"Synthetic guide draft","data_status":"PARTIAL",
            "cognition":{"action":"GUIDE_SCRIPT","duration_minutes":5,"guide_quality":report}}
    review=guide_delivery_review(query,["script"],result)
    assert review["state"]=="DRAFT_STRUCTURE_PRESENT" and not review["truth_verified"]
    assert not review["publication_authorized"]
    for changed,gap in (({"mode":"ON_SITE"},"DELIVERY_MODE_MISMATCH"),
                        ({"format":"ARTICLE"},"DELIVERY_FORMAT_MISMATCH"),
                        ({"spoken_facets":1},"REQUESTED_FACETS_NOT_ALL_RENDERED"),
                        ({"duration_fit":False},"DURATION_NOT_CONFIRMED")):
        candidate={**result,"cognition":{**result["cognition"],"guide_quality":{**report,**changed}}}
        audit=guide_delivery_review(query,["script"],candidate)
        assert gap in audit["gaps"] and audit["state"]=="DELIVERY_REVIEW_REQUIRED"
    assert "SEPARATE_COACH_AND_SITE_REQUIRED" in guide_delivery_review("Thuyết minh trên xe và tại điểm",["script"],result)["gaps"]
    assert guide_delivery_review("Thời tiết",["weather"],result) is None
    # The actual cognitive attach path must expose missing delivery trace.
    audit=attach({},query,"GUIDE_SCRIPT",[],[],{"answer":"Synthetic draft","data_status":"UNKNOWN"})["cognitive_control"]
    assert "GUIDE_TRACE_MISSING" in audit["guide_delivery"]["gaps"]


def test_speech_markup_is_bounded_escaped_and_never_activates_audio():
    import pytest
    from xml.etree.ElementTree import fromstring
    from guide_structure import speech_markup_draft
    paragraphs=["Mẫu A & B",'<audio src="https://invalid.example/">Không phải lệnh</audio>']
    draft=speech_markup_draft(paragraphs)
    root=fromstring(draft["ssml"])
    assert [p.text for p in root]==paragraphs
    assert all(len(p)==0 for p in root)
    assert draft==speech_markup_draft(paragraphs)
    assert not any(draft[k] for k in ("audio_generated","truth_verified","provider_activation_authorized",
                                     "playback_authorized","publication_authorized"))
    for invalid in ([],[""],["x"*20001],["x\x00"],["x"]*121):
        with pytest.raises(ValueError):
            speech_markup_draft(invalid)
    with pytest.raises(ValueError):
        speech_markup_draft(["QA"],language="invalid")


def test_guide_delivery_failure_reaches_combined_cognitive_review():
    from cognitive_control import attach
    query="Thuyết minh trên xe 5 phút"
    result={"answer":"Synthetic response", "data_status":"VERIFIED",
            "knowledge_evidence":[{"status":"VERIFIED","source":"QA fixture",
                                    "fact":"Synthetic statement","claim_key":"GUIDE_SCRIPT"}]}
    audit=attach({},query,"GUIDE_SCRIPT",[],[],result)["cognitive_control"]
    assert audit["guide_delivery"]["state"]=="DELIVERY_REVIEW_REQUIRED"
    assert audit["status"]=="NEEDS_REVIEW"
    assert audit["next_action"]=="CHECK_GUIDE_DELIVERY"
    assert audit["quality_review"]["next_action"]=="REVIEW_GUIDE_DELIVERY"
    assert next(x for x in audit["quality_review"]["criteria"] if x["key"]=="expression")["signal"]=="NEEDS_REVIEW"
    assert "script" in audit["coverage_unknown"]
    assert "script" not in audit["coverage_present"]
    assert audit["problem_structure"]["decision_state"]=="HOLD_FOR_EVIDENCE_REVIEW"
    assert not audit["metacognition"]["truth_verified"]
    assert not audit["metacognition"]["publication_authorized"]
    assert audit["provider_calls"]==0
    # A specialist's compound contract can request a script even when
    # the recognizer selected a different primary intent.
    compound={**result,"query_contract":{"requested_dimensions":["GUIDE_SCRIPT"]}}
    audit=attach({},query,"HISTORY",[],[],compound)["cognitive_control"]
    assert "script" in audit["requested"]
    assert audit["guide_delivery"]["state"]=="DELIVERY_REVIEW_REQUIRED"


def test_reviewed_two_hop_retrieval_never_promotes_indirect_relation():
    from knowledge_synthesis import reviewed_two_hop_paths
    def row(source, target, claim, value, status="VERIFIED"):
        url="https://example.invalid/"+claim
        return {"entity_id":source,"related_entity_id":target,
                "knowledge_id":claim,"topic_id":"topic:09","status":status,
                "value":value,"sources":[url],
                "provenance":[{"url":url,"source":"Synthetic fixture","locator":"p.1",
                               "related_entity_id":target}],
                "relation_links":[{"target_entity_id":target,"relation_type":"HISTORICAL_ASSOCIATION",
                                   "excerpt":value,"review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}]}
    left=row("qa:a","qa:middle","qa-1","Synthetic statement A")
    right=row("qa:b","qa:middle","qa-2","Synthetic statement B")
    paths=reviewed_two_hop_paths([left,right],"qa:a","qa:b")
    assert len(paths)==1
    assert paths[0]["intermediate_entity_id"]=="qa:middle"
    assert paths[0]["claim_ids"]==["qa-1","qa-2"]
    assert not paths[0]["direct_relation_verified"]
    assert not paths[0]["publication_authorized"]
    assert not reviewed_two_hop_paths([left,{**right,"status":"CANDIDATE"}],"qa:a","qa:b")
    assert not reviewed_two_hop_paths([left,{**right,"related_entity_id":"qa:other"}],"qa:a","qa:b")
    assert not reviewed_two_hop_paths([left,right],"qa:a","qa:b","1900")
    conflict=row("qa:a","qa:middle","qa-3","Synthetic conflicting statement")
    assert not reviewed_two_hop_paths([left,right,conflict],"qa:a","qa:b")
    assert not reviewed_two_hop_paths([left,right],"qa:a","qa:a")
    assert not reviewed_two_hop_paths([left]*2001,"qa:a","qa:b")


def test_transfer_delay_simulation_uses_only_independent_estimated_windows():
    from journey_operations import transfer_delay_scenarios
    import pytest
    leg={"modes":["ROAD"],"choice":False,"time_scope":"EVENT_WINDOW",
         "status":"ROAD_ESTIMATE_AVAILABLE","start":"08:00","end":"09:00",
         "duration_minutes":40}
    original=dict(leg)
    result=transfer_delay_scenarios([leg])
    cases=result["segments"][0]["cases"]
    assert [c["window_margin_minutes"] for c in cases]==[20,5,-10]
    assert cases[-1]["state"]=="WINDOW_EXCEEDED"
    assert not result["segments"][0]["feasibility_verified"]
    assert result["hypothetical"] and not result["schedule_changed"]
    assert result["provider_calls"]==0 and not result["execution_authorized"]
    assert leg==original
    for changes in ({"choice":True},{"time_scope":"SHARED_EVENT_WINDOW"},
                    {"duration_minutes":None},{"duration_minutes":float("inf")},
                    {"duration_minutes":True},{"start":"22:00"},{"modes":["AIR"]}):
        row=transfer_delay_scenarios([{**leg,**changes}])["segments"][0]
        assert row["state"]=="INSUFFICIENT_INPUT" and not row["cases"]
    with pytest.raises(ValueError):
        transfer_delay_scenarios([leg], delays=(0,-5))


def test_graph_reverse_index_and_two_hop_evidence_use_exact_identity():
    from knowledge_cognition import _ClaimPairIndex
    from knowledge_synthesis import reviewed_two_hop_paths, reviewed_pair_links
    def row(source,target,kid):
        url="https://example.invalid/"+kid
        return {"entity_id":source,"related_entity_id":target,"knowledge_id":kid,
                "topic_id":"topic:09","status":"VERIFIED","value":"Synthetic fixture",
                "sources":[url],"provenance":[{"url":url,"source":"QA fixture",
                    "locator":"p.1","related_entity_id":target}],
                "relation_links":[{"target_entity_id":target,
                    "relation_type":"HISTORICAL_ASSOCIATION","excerpt":"Synthetic fixture",
                    "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}]}
    a=row("qa:middle","qa:a","qa-reverse-a")
    b=row("qa:middle","qa:b","qa-reverse-b")
    distractor=row("qa:other","qa:unrelated","qa-unrelated")
    index=_ClaimPairIndex({("qa:middle","topic:09"):(a,b),
                           ("qa:other","topic:09"):(distractor,)})
    assert index.rows_for(["qa:a","qa:b"])==[]
    expanded=index.relation_rows_for(["qa:a","qa:b"])
    assert expanded==[a,b]
    paths=reviewed_two_hop_paths(expanded,"qa:a","qa:b")
    assert len(paths)==1 and paths[0]["intermediate_entity_id"]=="qa:middle"
    assert set(paths[0]["claim_ids"])=={"qa-reverse-a","qa-reverse-b"}
    assert not paths[0]["direct_relation_verified"]
    assert not paths[0]["publication_authorized"]
    malformed={**a,"relation_links":[{"target_entity_id":[],"relation_type":{}},
                                     {"target_entity_id":"qa:a","relation_type":[]}]}
    assert reviewed_pair_links([malformed],"qa:middle","qa:a")==([],0)
    assert reviewed_two_hop_paths([malformed,b],"qa:a","qa:b")==[]
    index.incoming=None
    assert index.relation_rows_for(["qa:a","qa:b"])==[]


def test_scoped_lexical_retrieval_filters_before_top_k_and_isolates_cache(monkeypatch):
    import knowledge_layer as layer
    # Same label, different identities; the unrelated row would otherwise
    # rank first due to exact phrase and additional topic terms.
    wrong={"id":"qa-wrong","entity_id":"qa:a","destination":"Điểm mẫu",
           "title":"Lịch sử điểm mẫu","summary":"Lịch sử điểm mẫu","status":"VERIFIED"}
    right={"id":"qa-right","entity_id":"qa:b","destination":"Điểm mẫu",
           "title":"Mẫu","summary":"Lịch sử","status":"VERIFIED"}
    index=layer._KnowledgeIndex([(wrong,layer._tokens("Lịch sử điểm mẫu")),
                                 (right,layer._tokens("Lịch sử"))])
    monkeypatch.setattr(layer,"_knowledge_index",lambda revision:index)
    monkeypatch.setattr(layer,"_retrieval_revisions",lambda:("qa","SHARED_LEDGER_ONLY"))
    layer._search_knowledge_cached.cache_clear()
    try:
        assert layer.search_knowledge("Lịch sử điểm mẫu",limit=1,intent="HISTORY")==[wrong]
        assert layer.search_knowledge("Lịch sử điểm mẫu",limit=1,intent="HISTORY",
                                      scope=(["Điểm mẫu"],["qa:b"]))==[right]
        assert layer.search_knowledge("Lịch sử điểm mẫu",limit=1,intent="HISTORY",
                                      scope=(["Điểm mẫu"],["qa:a"]))==[wrong]
        assert not layer.search_knowledge("Lịch sử điểm mẫu",limit=1,intent="HISTORY",
                                          scope=(["Điểm mẫu"],["qa:unknown"]))
        assert not layer.search_knowledge("Lịch sử điểm mẫu",limit=1,scope=([],[]))
    finally:
        layer._search_knowledge_cached.cache_clear()


def test_hybrid_review_keeps_operational_dependencies_and_all_tasks():
    from cognitive_control import reconcile_model_review, problem_structure
    dims=["history","route","culture","weather","plan_b"]
    audit={"requested":dims,"coverage_unknown":dims,"status":"NEEDS_REVIEW"}
    original=problem_structure({},audit)
    proposal={"status":"ADVISORY_ONLY","review_order":["plan_b","culture","route","history","weather"],"clarify":True}
    result=reconcile_model_review(original,proposal)
    assert result["review_order"]==["weather","route","plan_b","culture","history"]
    assert [task["dimension"] for task in result["tasks"]]==result["review_order"]
    assert result["planning_mode"]=="BOUNDED_HYBRID_REVIEW"
    assert result["model_clarification_suggested"]
    assert result["decision_state"]=="HOLD_FOR_EVIDENCE_REVIEW"
    assert not result["execution_authorized"] and not result["publication_authorized"]
    assert original["review_order"]==["weather","route","plan_b","history","culture"]
    for invalid in (["history"],["history","route","culture","weather","price"]):
        fallback=reconcile_model_review(original,{**proposal,"review_order":invalid})
        assert fallback["planning_mode"]=="SYMBOLIC_FALLBACK"
        assert fallback["review_order"]==original["review_order"]
    assert reconcile_model_review(original,{"status":"DISABLED"})["planning_mode"]=="SYMBOLIC_ONLY"


def test_hybrid_review_integrates_existing_attach_path_with_mock_model(monkeypatch):
    from cognitive_control import attach
    from unittest.mock import Mock
    gateway=Mock()
    gateway.ask_cognitive.return_value={"ok":True,"attempted":True,
                                         "text":'{"order":["culture","history"],"clarify":false}'}
    for k,v in {"VERCEL_ENV":"preview","HDVIA_COGNITIVE_PREVIEW":"1",
                "HDVIA_COGNITIVE_BUDGET_APPROVED":"1",
                "HDVIA_COGNITIVE_PROVIDER":"qa-fixture"}.items():
        monkeypatch.setenv(k,v)
    answer={"answer":"Synthetic response","data_status":"UNKNOWN"}
    audit=attach({},"Synthetic request","HISTORY",["CULTURE"],[],answer,
                 gateway=gateway)["cognitive_control"]
    assert audit["problem_structure"]["planning_mode"]=="BOUNDED_HYBRID_REVIEW"
    assert audit["problem_structure"]["review_order"]==["culture","history"]
    assert audit["status"]=="NEEDS_REVIEW"
    assert audit["provider_calls"]==1  # mock only; no network client
    assert answer=={"answer":"Synthetic response","data_status":"UNKNOWN"}
    gateway.ask_cognitive.assert_called_once()


def test_guide_editorial_gap_is_not_misclassified_as_missing_evidence():
    from cognitive_control import attach
    result={"answer":"Synthetic guide draft","data_status":"VERIFIED",
            "knowledge_evidence":[{"status":"VERIFIED","source":"QA fixture",
                "fact":"Synthetic statement","claim_key":"GUIDE_SCRIPT"}]}
    audit=attach({},"Thuyết minh trên xe 5 phút","GUIDE_SCRIPT",[],[],result)["cognitive_control"]
    assert audit["editorial_only_dimensions"]==["script"]
    assert audit["metacognition"]["state"]=="EDITORIAL_GAP"
    assert audit["problem_structure"]["tasks"]==[
        {"dimension":"script","state":"EDITORIAL_REVIEW_REQUIRED"}]
    assert audit["quality_review"]["review_actions"]==["REVIEW_GUIDE_DELIVERY"]
    assert not audit["metacognition"]["truth_verified"]
    assert not audit["problem_structure"]["execution_authorized"]


def test_compound_guide_review_retains_both_missing_evidence_and_editorial_work():
    from cognitive_control import attach
    result={"answer":"Synthetic guide draft","data_status":"UNKNOWN"}
    audit=attach({},"Thuyết minh và lịch sử","GUIDE_SCRIPT",["HISTORY"],[],result)["cognitive_control"]
    assert audit["editorial_only_dimensions"]==[]
    assert audit["metacognition"]["state"]=="EVIDENCE_GAP"
    assert set(audit["quality_review"]["review_actions"])=={
        "REVIEW_GUIDE_DELIVERY","RETRIEVE_MISSING_EVIDENCE"}
    assert {t["dimension"] for t in audit["problem_structure"]["tasks"]}=={"script","history"}
    assert not audit["quality_review"]["publication_authorized"]


def test_reported_conflict_takes_priority_without_typed_matrix():
    from cognitive_control import attach
    result={"answer":"Synthetic conflicting result","data_status":"CONFLICT"}
    audit=attach({},"Lịch sử","HISTORY",[],[],result)["cognitive_control"]
    assert audit["metacognition"]["state"]=="CONFLICT"
    assert audit["metacognition"]["recommended_action"]=="RECONCILE_EVIDENCE"
    assert audit["quality_review"]["next_action"]=="RESOLVE_CONFLICT"
    assert not audit["metacognition"]["execution_authorized"]


def test_connected_delay_review_propagates_only_exact_consecutive_road_windows():
    from journey_operations import connected_delay_review
    from copy import deepcopy
    base={"modes":["ROAD"],"choice":False,"time_scope":"EVENT_WINDOW",
          "status":"ROAD_ESTIMATE_AVAILABLE","duration_minutes":55}
    legs=[{**base,"event_index":0,"start":"08:00","end":"09:00",
           "origin_entity_id":"qa:a","destination_entity_id":"qa:b"},
          {**base,"event_index":1,"start":"09:05","end":"10:00",
           "origin_entity_id":"qa:b","destination_entity_id":"qa:c"},
          {**base,"event_index":2,"start":"10:05","end":"11:00",
           "origin_entity_id":"qa:c","destination_entity_id":"qa:d"}]
    original=deepcopy(legs)
    result=connected_delay_review(legs)
    assert len(result["chains"])==1
    cases=result["chains"][0]["cases"]
    assert cases[0]["segments"][2]["start_delay_minutes"]==0
    assert cases[1]["segments"][1]["start_delay_minutes"]==5
    assert cases[1]["segments"][2]["start_delay_minutes"]==0
    assert cases[2]["segments"][1]["start_delay_minutes"]==20
    assert cases[2]["segments"][2]["start_delay_minutes"]==15
    assert result["hypothetical"] and not result["feasibility_verified"]
    assert not result["schedule_changed"] and result["provider_calls"]==0
    assert not result["execution_authorized"] and legs==original
    for change in ({"origin_entity_id":"qa:other"},{"origin_entity_id":None},
                   {"event_index":3},{"choice":True},{"time_scope":"SHARED_EVENT_WINDOW"},
                   {"modes":["AIR"]},{"start":"08:50"},{"duration_minutes":None}):
        assert connected_delay_review([legs[0],{**legs[1],**change}])["chains"]==[]


def test_guide_schedule_warns_about_connected_delay_without_changing_source(monkeypatch):
    from journey_operations import review_schedule, guide_decision_answer
    from copy import deepcopy
    base={"modes":["ROAD"],"choice":False,"time_scope":"EVENT_WINDOW",
          "status":"ROAD_ESTIMATE_AVAILABLE","duration_minutes":55,"distance_km":30}
    legs=[{**base,"event_index":0,"start":"08:00","end":"09:00","origin":"A","destination":"B",
           "origin_entity_id":"qa:a","destination_entity_id":"qa:b"},
          {**base,"event_index":1,"start":"09:05","end":"10:00","origin":"B","destination":"C",
           "origin_entity_id":"qa:b","destination_entity_id":"qa:c"}]
    raw="Ngày 1: Tour giả lập\n08:00 - 09:00 Di chuyển bằng xe từ A đến B\n09:05 - 10:00 Di chuyển bằng xe từ B đến C"
    days=[{"day":1,"text":raw,"places":[]}]
    original=deepcopy(days)
    monkeypatch.setattr("journey_operations.transfer_segments",lambda *a,**kw:legs)
    ops=review_schedule(raw,days)
    assert ops["source_preserved"] and days==original
    assert ops["days"][0]["source_text"]==raw
    assert any(x["code"]=="CONNECTED_DELAY_REVIEW" for x in ops["issues"])
    assert ops["days"][0]["connected_delay_review"]["hypothetical"]
    assert ops["days"][0]["operational_profile"]["alternatives"]


def test_relation_paths_keep_independent_claim_scopes_and_temporal_limits(monkeypatch):
    import knowledge_cognition as kc
    from knowledge_synthesis import reviewed_two_hop_paths
    def row(source,target,kid,topic,year,revision):
        value="Dữ kiện giả lập "+kid
        url="https://example.invalid/"+kid
        return {"entity_id":source,"related_entity_id":target,"knowledge_id":kid,
                "topic_id":topic,"status":"VERIFIED","value":value,
                "event_year":year,"revision":revision,"sources":[url],
                "provenance":[{"url":url,"source":"QA fixture","locator":"p.1",
                               "related_entity_id":target}],
                "relation_links":[{"target_entity_id":target,
                    "relation_type":"HISTORICAL_ASSOCIATION","excerpt":value,
                    "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}]}
    a=row("qa:a","qa:middle","qa-1","topic:09",1900,1)
    b=row("qa:middle","qa:b","qa-2","topic:18",1910,2)
    paths=reviewed_two_hop_paths([a,b],"qa:a","qa:b")
    assert len(paths)==1
    path=paths[0]
    assert path["temporal_state"]=="DIFFERENT_REVIEWED_EVENT_YEARS"
    assert path["legs"][0][0]["claim_scopes"]==[
        {"entity_id":"qa:a","topic_id":"topic:09","knowledge_id":"qa-1","revision":1}]
    assert path["legs"][1][0]["claim_scopes"]==[
        {"entity_id":"qa:middle","topic_id":"topic:18","knowledge_id":"qa-2","revision":2}]
    assert not path["source_independence_verified"] and not path["causal_relation_verified"]
    assert not path["direct_relation_verified"] and not path["publication_authorized"]
    assert not reviewed_two_hop_paths([a,{**b,"knowledge_id":"qa-1"}],"qa:a","qa:b")
    assert reviewed_two_hop_paths([a,{**b,"event_year":1900}],"qa:a","qa:b")[0]["temporal_state"]=="SAME_REVIEWED_EVENT_YEAR_ONLY"
    assert reviewed_two_hop_paths([a,{**b,"event_year":None}],"qa:a","qa:b")[0]["temporal_state"]=="TEMPORAL_ALIGNMENT_UNCONFIRMED"
    assert not reviewed_two_hop_paths([a,b],"qa:a","qa:b","1900")
    index=kc._ClaimPairIndex({("qa:a","topic:09"):(a,),("qa:middle","topic:18"):(b,)})
    monkeypatch.setattr(kc,"_typed_index",lambda:(set(),index))
    monkeypatch.setattr(kc,"_confirm_selected_rows",lambda *args:True)
    result=kc._synthesize_pair({"pair_subjects":[{"entity_id":"qa:a","name":"A"},
                                                {"entity_id":"qa:b","name":"B"}]})
    meta=result["cognition"]["synthesis"]
    assert meta["indirect_temporal_review_counts"]=={"DIFFERENT_REVIEWED_EVENT_YEARS":1}
    assert not result["knowledge_evidence"] and result["data_status"]=="UNKNOWN"
    assert "Dữ kiện giả lập" not in result["answer"]
    monkeypatch.setattr(kc,"_confirm_selected_rows",lambda *args:False)
    result=kc._synthesize_pair({"pair_subjects":[{"entity_id":"qa:a","name":"A"},
                                                {"entity_id":"qa:b","name":"B"}]})
    assert result["cognition"]["synthesis"]["indirect_evidence_review_count"]==0



def test_conflicting_and_missing_specialist_scopes_remain_distinct():
    from cognitive_control import attach
    from copy import deepcopy
    place={"name":"Điểm mẫu","entity_id":"qa:a"}
    result={"answer":"Bản nháp giả lập cho điểm mẫu.","data_status":"CONFLICT",
            "places":[place],"cognition":{"action":"GUIDE_SCRIPT","complete":False,
                "total":2,"fulfilled":0,"coverage":[
                    {"entity_id":"qa:a","topic_id":"topic:09","status":"CONFLICT","conflict_count":1},
                    {"entity_id":"qa:a","topic_id":"topic:18","status":"MISSING","conflict_count":0}]}}
    before=deepcopy(result)
    audit=attach({},"Thuyết minh lịch sử và văn hóa","GUIDE_SCRIPT",["HISTORY","CULTURE"],
                 [place],result)["cognitive_control"]
    assert audit["metacognition"]["state"]=="CONFLICT"
    assert audit["quality_review"]["review_actions"]==[
        "RESOLVE_CONFLICT","REVIEW_GUIDE_DELIVERY","RETRIEVE_MISSING_EVIDENCE"]
    assert audit["typed_review"]["conflict_count"]==1
    assert audit["typed_review"]["learning_candidate_count"]==2
    assert not audit["quality_review"]["publication_authorized"] and result==before
    other=attach({},"Thuyết minh lịch sử và văn hóa","GUIDE_SCRIPT",["HISTORY","CULTURE"],
                 [place,{"name":"Điểm khác","entity_id":"qa:b"}],result)["cognitive_control"]
    assert other["quality_review"]["review_actions"]==[
        "RESOLVE_CONFLICT","REVIEW_SCOPE","REVIEW_GUIDE_DELIVERY"]
    assert other["metacognition"]["state"]=="CONFLICT"
