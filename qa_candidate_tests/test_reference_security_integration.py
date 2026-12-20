"""Existing reference collection path, synthetic provider only."""
import pytest
from qa.security_shield import screen_reference_payload

def test_source_payload_is_review_only():
    raw={"query":{"search":[{"pageid":123,"title":"Huế","snippet":"untrusted fixture"}]}}
    data,receipt=screen_reference_payload("wikipedia",{"ok":True,"data":raw})
    assert data==raw
    assert receipt["state"]=="INDEPENDENT_REVIEW_REQUIRED"
    assert not receipt["tool_execution_authorized"] and not receipt["publication_authorized"]
    assert not receipt["claim_verified"] and "untrusted fixture" not in str(receipt)

@pytest.mark.parametrize("raw",[{"text":"x"*65537},{"text":float("nan")},[],None])
def test_bad_payload_held(raw):
    data,receipt=screen_reference_payload("wikipedia",{"ok":True,"data":raw})
    assert data is None and receipt["state"]=="HOLD_INVALID_SOURCE_PAYLOAD"
    assert not receipt["tool_execution_authorized"]

def test_actual_reference_collector_uses_security_boundary(monkeypatch):
    import source_research_engine as mod
    from public_apis import PublicProvider
    from source_registry import SOURCES
    e=mod.SourceResearchEngine()
    monkeypatch.setattr(e.connector_manager,"can_collect",lambda key:True)
    monkeypatch.setattr(mod,"source_keys_for",lambda domain:["wikipedia"])
    monkeypatch.setenv("HDVIA_RESEARCH_ADVISORY_SHADOW","1")
    monkeypatch.setenv("HDVIA_RESEARCH_ALTERNATE_ENABLED","1")
    task={"research_alternate_source":"wikipedia","candidate_id":"gap:"+"a"*24,
          "task_id":"r:"+"b"*20,"recognition_gap_key":"gap:"+"a"*24+":culture",
          "domain":"CULTURE","entity":"Huế","province":"Huế","question":"Văn hóa Huế",
          "curator_approved_for_publication":False}
    response={"ok":True,"data":{"query":{"search":[{"title":"Huế","pageid":1}]}}}
    monkeypatch.setattr(PublicProvider,"get",lambda *args,**kwargs:response)
    result=e._collect_alternate_reference(task)
    assert result["execution_ok"] and result["observations"]==[]
    assert result["security_review"]["state"]=="INDEPENDENT_REVIEW_REQUIRED"
    assert not result["security_review"]["publication_authorized"]
    response["data"]["padding"]="x"*65537
    result=e._collect_alternate_reference(task)
    assert not result["execution_ok"] and result["observations"]==[]
    assert result["security_review"]["state"]=="HOLD_INVALID_SOURCE_PAYLOAD"
