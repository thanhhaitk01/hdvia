"""Independent reviewed aspects, one exact phenomenon; no inferred causation."""
from knowledge_synthesis import collect_explanation
from cognitive_evidence_bridge import typed_review
import knowledge_cognition as cognition

KEY="phan tich nguyen nhan mau"


def row(aspect, *, target="fixture", year=1900, topic="topic:09", suffix=""):
    value="Dữ kiện kiểm thử "+aspect+suffix
    url="https://example.invalid/"+aspect.lower()
    return {"entity_id":"qa:a","topic_id":topic,"knowledge_id":"qa:"+aspect+suffix,
            "status":"VERIFIED","value":value,"sources":[url],
            "provenance":[{"source":"QA","url":url,"locator":"p1"}],
            "event_year":year,"scope":"Phạm vi mẫu",
            "explanation_annotations":[{"aspect":aspect,"target_key":target,
                "request_keys":[KEY],"review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM",
                "excerpt":value}]}


def test_independent_aspects_render_in_actual_synthesis(monkeypatch):
    records=[row("SIGNIFICANCE",topic="topic:18"),row("PROCESS"),row("CAUSE")]
    index={("qa:a","topic:09"):tuple(records[1:]),("qa:a","topic:18"):(records[0],)}
    monkeypatch.setattr(cognition,"_typed_index",lambda:({"qa:a"},index))
    calls=[]
    def confirm(rows,ids,consumer):
        calls.append((ids,consumer))
        return True
    monkeypatch.setattr(cognition,"_confirm_selected_rows",confirm)
    result=cognition.synthesize({"action":"EXPLAIN","explain_subject":{"entity_id":"qa:a","name":"Địa danh mẫu"},"analysis_key":KEY})
    assert [e["claim_slot"] for e in result["knowledge_evidence"]]==["CAUSE","PROCESS","SIGNIFICANCE"]
    assert all(e["fact"] in result["answer"] and e["event_year"]==1900 for e in result["knowledge_evidence"])
    assert len(calls)==3
    assert result["data_status"]=="PARTIAL" and not result["cognition"]["complete"]
    assert typed_review(result)["status"]=="NEEDS_REVIEW"


def test_different_phenomena_or_temporal_scope_still_hold():
    assert collect_explanation([row("CAUSE"),row("PROCESS",target="different")],"qa:a",KEY)==([],1)
    assert collect_explanation([row("CAUSE"),row("PROCESS",year=1901)],"qa:a",KEY)==([],1)


def test_conflicting_same_aspect_or_topic_still_hold():
    assert collect_explanation([row("CAUSE"),row("CAUSE",suffix=" khác"),row("PROCESS")],"qa:a",KEY)==([],1)
    assert collect_explanation([row("CAUSE"),row("CAUSE",topic="topic:18")],"qa:a",KEY)==([],1)


def test_unconfirmed_aspect_is_not_rendered(monkeypatch):
    records=[row("CAUSE"),row("PROCESS")]
    monkeypatch.setattr(cognition,"_typed_index",lambda:({"qa:a"},{("qa:a","topic:09"):tuple(records)}))
    monkeypatch.setattr(cognition,"_confirm_selected_rows",lambda rows,ids,consumer:ids!=["qa:PROCESS"])
    result=cognition.synthesize({"action":"EXPLAIN","explain_subject":{"entity_id":"qa:a","name":"Địa danh mẫu"},"analysis_key":KEY})
    assert [e["claim_slot"] for e in result["knowledge_evidence"]]==["CAUSE"]
    assert "Dữ kiện kiểm thử PROCESS" not in result["answer"]
    assert result["cognition"]["coverage"][0]["unconfirmed_fact_count"]==1
    assert not result["cognition"]["complete"]
