"""Reviewed relation and explanation excerpts retain their original scope."""
from knowledge_synthesis import reviewed_pair_links, collect_explanation, scoped_excerpt_text


def row(**overrides):
    url="https://example.invalid/fixture"
    return {"entity_id":"qa:a","topic_id":"topic:09","knowledge_id":"qa:claim",
            "status":"VERIFIED","value":"Dữ kiện mẫu","sources":[url],
            "provenance":[{"source":"QA","url":url,"locator":"p1"}],
            "event_year":1900,"as_of":"2025","scope":"Phạm vi mẫu",
            "relation_links":[{"target_entity_id":"qa:b",
               "relation_type":"HISTORICAL_ASSOCIATION",
               "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM","excerpt":"Dữ kiện mẫu"}],
            "explanation_annotations":[{"aspect":"CAUSE","target_key":"fixture",
               "request_keys":["phan tich nguyen nhan mau"],
               "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM","excerpt":"Dữ kiện mẫu"}],
            **overrides}


def test_relation_preserves_temporal_scope_in_actual_synthesis(monkeypatch):
    import knowledge_cognition as mod
    record=row()
    monkeypatch.setattr(mod,"_typed_index",lambda:({"qa:a"},{("qa:a","topic:09"):(record,)}))
    monkeypatch.setattr(mod,"_confirm_selected_rows",lambda *a:True)
    result=mod.synthesize({"action":"RELATION","pair_subjects":[
        {"entity_id":"qa:a","name":"A"},{"entity_id":"qa:b","name":"B"}],"year":"1900"})
    assert "năm sự kiện: 1900" in result["answer"]
    assert "phạm vi: Phạm vi mẫu" in result["answer"]
    assert result["knowledge_evidence"][0]["event_year"]==1900
    assert result["data_status"]=="PARTIAL"
    assert not result["cognition"]["complete"]


def test_unscoped_relation_does_not_merge_different_years():
    rows=[row(),row(knowledge_id="qa:other",event_year=1901)]
    assert reviewed_pair_links(rows,"qa:a","qa:b")==([],1)
    links,conflicts=reviewed_pair_links(rows,"qa:a","qa:b","1901")
    assert conflicts==0 and links[0]["event_year"]==1901


def test_explanation_scope_retained_without_inferred_causation():
    facts,conflicts=collect_explanation([row()],"qa:a","phan tich nguyen nhan mau")
    assert conflicts==0 and len(facts)==1
    assert facts[0]["fact"]=="Dữ kiện mẫu"
    assert "mốc: 2025" in scoped_excerpt_text(facts[0])
    assert "phạm vi: Phạm vi mẫu" in scoped_excerpt_text(facts[0])


def test_explanation_different_scope_not_collapsed():
    records=[row(),row(knowledge_id="qa:other",scope="Phạm vi khác")]
    assert collect_explanation(records,"qa:a","phan tich nguyen nhan mau")==([],1)


def test_malformed_scope_not_used():
    assert reviewed_pair_links([row(event_year=True)],"qa:a","qa:b")==([],0)
    assert collect_explanation([row(scope=[])],"qa:a","phan tich nguyen nhan mau")==([],0)
