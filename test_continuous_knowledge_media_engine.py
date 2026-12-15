import json
import tempfile
from pathlib import Path
import importlib.util

ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('ckm',ROOT/'continuous_knowledge_media_engine.py')
ckm=importlib.util.module_from_spec(spec); spec.loader.exec_module(ckm)

def test_candidate_selection_is_provenance_first():
    good={"source_id":"wikimedia_vi","source":"https://vi.wikipedia.org/wiki/X","title":"Điểm X","target":"X","content":""*0+"Một nội dung có độ dài đủ để vượt qua ngưỡng kiểm tra nguồn mở của HDVIA và được giữ lại dưới dạng tham chiếu hoạt động."}
    bad={"source_id":"unknown","title":"X","target":"X","content":"Nội dung đủ dài nhưng nguồn không nằm trong chính sách tự động."}
    assert ckm.candidate_to_knowledge(good)["status"] == "ACTIVE"
    assert ckm.candidate_to_knowledge(bad) is None

def test_merge_is_idempotent():
    rows=[{"knowledge_id":"kn:1","title":"A"}]
    out,changed=ckm.merge_by_id(rows,[{"knowledge_id":"kn:1","title":"A"}],"knowledge_id")
    assert changed==0 and len(out)==1

def test_fingerprint_changes_are_detectable():
    a={"title":"A","content":"one"}; b={"title":"A","content":"two"}
    assert ckm.fp(a)!=ckm.fp(b)


def test_legacy_media_projection_uses_current_publication_gate():
    from media_warehouse import build_media_record
    good=build_media_record(entity_id="qa:place",entity_name="QA",
        candidate={"url":"https://example.invalid/image.jpg","source_url":"https://example.invalid/file",
                   "license":"CC BY 4.0","artist":"QA creator"},
        score=95,confidence="HIGH",evidence={"visual_verification":{"status":"VERIFIED",
        "score":95,"verdict":"MATCH","observed_subjects":["QA"],"contradictions":[]}})
    public=ckm.media_to_legacy(good)
    assert public["status"]=="ACTIVE" and public["url"]==good["url"]
    assert public["entity_id"]=="qa:place"
    for changed in ({"status":"REVOKED"},{"publication_authorized":False},
                    {"license":"CC BY-NC 4.0"},{"evidence":{}},{"artist":""},
                    {"identity_binding":{"publication_authorized":False}}):
        blocked=ckm.media_to_legacy({**good,**changed})
        assert blocked["status"]=="REFERENCE"
        assert blocked["url"]=="" and not blocked["publication_authorized"]
        assert not blocked["verified"]


def test_warehouse_replay_does_not_refresh_evidence_or_report_changes(tmp_path,monkeypatch):
    for name in ("CANDIDATES","SMART","MEDIA","AUTO_SEED","CANONICAL_SEED","STATE"):
        monkeypatch.setattr(ckm,name,tmp_path/(name+".json"))
    ckm.save(ckm.CANDIDATES,{"records":[{
        "source_id":"wikimedia_vi","source":"https://vi.wikipedia.org/wiki/X",
        "title":"Điểm X","target":"X","content":"Nội dung tham chiếu đủ dài. "*6}]})
    ckm.save(ckm.CANONICAL_SEED,{"destinations":[{"destination_id":"dst:x","name":"X",
        "admin_id":"adm:x"}],"administrative":[{"admin_id":"adm:x","name":"Tỉnh X"}]})
    ckm.save(ckm.SMART,{"profiles":{}})
    ckm.save(ckm.MEDIA,{"records":[]})
    real_builder=ckm.build_core_linkage_resolver
    builds=[]
    def count(core):
        builds.append(1)
        return real_builder(core)
    monkeypatch.setattr(ckm,"build_core_linkage_resolver",count)
    monkeypatch.setattr(ckm,"now",lambda:"2026-12-15T00:00:00Z")
    first=ckm.run_once()
    before=ckm.load(ckm.AUTO_SEED,{})
    monkeypatch.setattr(ckm,"now",lambda:"2026-12-15T00:03:00Z")
    second=ckm.run_once()
    after=ckm.load(ckm.AUTO_SEED,{})
    assert first["knowledge_changed"]==first["core_changed"]==1
    assert all(second[k]==0 for k in ("knowledge_changed","core_changed","media_changed",
        "lineage_changed","material_changes"))
    assert before["legacy"]==after["legacy"] and before["core"]==after["core"]
    assert after["legacy"]["knowledge"][0]["collected_at"] is None
    assert after["core"]["knowledge"][0]["destination_id"]=="dst:x"
    assert len(builds)==2
    keys=ckm.load(ckm.STATE,{})["fingerprints"]
    assert any(k.startswith("legacy:knowledge:") for k in keys)
    assert any(k.startswith("core:knowledge:") for k in keys)
