from smart_knowledge_acquisition import SmartKnowledgeAcquirer


class FakeAdapter:
    def geocode(self, name):
        return {"ok": True, "data": {"results": [{"latitude": 16.0544, "longitude": 108.2022}]}}
    def wikidata(self, q, limit=5):
        return {"ok": True, "data": {"search": [{"id": "Q5119", "label": "Da Nang", "description": "city in Vietnam"}]}}
    def wikipedia(self, q, lang="vi", limit=5):
        return {"ok": True, "data": {"query": {"search": [{"title": "Đà Nẵng" if lang == "vi" else "Da Nang"}]}}}
    def wikipedia_page(self, title, lang="vi"):
        return {"ok": True, "data": {"extract": "Đà Nẵng là thành phố ven biển ở miền Trung Việt Nam với nhiều giá trị du lịch."}}
    def osm_search(self, q, limit=5):
        return {"ok": True, "data": {"results": [{"name": "Da Nang", "display_name": "Da Nang, Vietnam"}]}}

class FakeImage:
    def resolve(self, *args, **kwargs):
        return {"ok": False, "confidence": "NONE"}


def test_smart_acquisition_builds_multisource_reference_profile(monkeypatch):
    acq=SmartKnowledgeAcquirer(FakeAdapter())
    monkeypatch.setattr(acq, "image_resolver", FakeImage())
    out=acq.acquire("Đà Nẵng")
    assert out["ok"] is True
    p=out["profile"]
    assert p["wikipedia"]["vi_extract"]
    assert "Wikipedia tiếng Việt" in p["sources"]
    assert "OpenStreetMap" in p["sources"]
    assert p["status"] in {"REFERENCE", "CANDIDATE"}


def test_sync_workflow_and_cache_contract():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    workflow=(root/".github/workflows/hdvia-open-data-agent.yml").read_text(encoding="utf-8")
    assert "scripts_smart_knowledge_sync.py" in workflow
    cache=root/"data/warehouse/smart_knowledge_cache.json"
    assert cache.exists()
    assert "REFERENCE_ONLY" in cache.read_text(encoding="utf-8")


def test_topic_aware_acquisition_collects_missing_domains(monkeypatch):
    acq=SmartKnowledgeAcquirer(FakeAdapter())
    monkeypatch.setattr(acq, "image_resolver", FakeImage())
    out=acq.acquire("Đà Nẵng", domains=["history", "food"])
    assert out["ok"] is True
    blocks=out["profile"]["knowledge_blocks"]
    assert {b["domain"] for b in blocks} == {"history", "food"}
    assert all(b["extract"] for b in blocks)



def test_smart_acquisition_tolerates_nested_provider_result_rows(monkeypatch):
    class NestedRowsAdapter(FakeAdapter):
        def geocode(self, name):
            return {"ok": True, "data": {"results": [[
                {"latitude": 16.0544, "longitude": 108.2022}
            ]]}}
        def wikipedia(self, q, lang="vi", limit=5):
            return {"ok": True, "data": {"query": {"search": [[
                {"title": "Đà Nẵng" if lang == "vi" else "Da Nang"}
            ]]}}}
        def wikidata(self, q, limit=5):
            return {"ok": True, "data": {"search": [[
                {"id": "Q5119", "label": "Da Nang", "description": "city in Vietnam"}
            ]]}}
    acq=SmartKnowledgeAcquirer(NestedRowsAdapter())
    monkeypatch.setattr(acq, "image_resolver", FakeImage())
    out=acq.acquire("Đà Nẵng")
    assert out["ok"] is True
    assert out["profile"]["coordinates"] == {"lat": 16.0544, "lon": 108.2022}
    assert out["profile"]["knowledge_blocks"]
    assert out["profile"]["related_entities"]


def test_continuous_learning_schedule_does_not_cancel_active_data_sync():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    workflow=(root/".github/workflows/hdvia-continuous-knowledge-media.yml").read_text(encoding="utf-8")
    assert "cron: '*/3 * * * *'" in workflow
    assert "group: hdvia-data-sync" in workflow
    assert "cancel-in-progress: false" in workflow
    assert "gh run cancel" not in workflow


def test_research_memory_self_qa_uses_memory_record_contract(tmp_path):
    import json
    from self_qa_engine import audit_research_memory
    path=tmp_path/"research_memory.jsonl"
    path.write_text(json.dumps({
        "memory_id":"rm:test", "question":"Cần nghiên cứu điều gì?",
        "domain":"HISTORY", "decision":"RESEARCH_AGAIN",
        "observed_at":"2026-12-05T00:00:00Z",
        "source_stats":{"source_count":0,"status":"UNVERIFIED"}
    }, ensure_ascii=False)+"\\n", encoding="utf-8")
    result=audit_research_memory(path)
    assert result["passed"] is True
    assert result["records"] == 1


def test_sync_rejects_empty_or_degraded_profiles_and_preserves_richer_data():
    from scripts_smart_knowledge_sync import profile_has_evidence, should_replace_profile
    existing={
        "status":"REFERENCE", "confidence":"HIGH",
        "sources":["Wikipedia tiếng Việt","Wikidata","OpenStreetMap"],
        "knowledge_blocks":[{"extract":"Lịch sử và văn hóa địa phương"}],
        "related_entities":[{"label":"Di tích"}],
    }
    empty={"status":"CANDIDATE","confidence":"LOW","sources":[],"knowledge_blocks":[]}
    degraded={"status":"CANDIDATE","confidence":"LOW","sources":["OpenVerse"],"knowledge_blocks":[]}
    richer={"status":"REFERENCE","confidence":"HIGH","sources":["Wikipedia","Wikidata","OpenStreetMap","UNESCO"],
            "knowledge_blocks":[{"extract":"Lịch sử"},{"extract":"Văn hóa"}],"related_entities":[{"label":"A"},{"label":"B"}]}
    assert profile_has_evidence(existing) is True
    assert profile_has_evidence(empty) is False
    assert should_replace_profile(existing, empty) is False
    assert should_replace_profile(existing, degraded) is False
    assert should_replace_profile(existing, richer) is True
