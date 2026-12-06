import json
from pathlib import Path
from knowledge_layer import load_typed_claims
from knowledge_recognition import recognize
from knowledge_cognition import BY_ID
from conversation_engine import ConversationIntelligenceEngine
import pytest

ROOT=Path(__file__).resolve().parents[1]

def test_seed_identity_and_topic_contract():
    rows=json.loads((ROOT/"data/warehouse/typed_knowledge_seed_v3.json").read_text())["records"]
    assert len(rows)==40
    assert len({r["knowledge_id"] for r in rows})==len(rows)
    assert len({(r["entity_id"],r["topic_id"]) for r in rows})==len(rows)
    for r in rows:
        subject=recognize(r["entity"])
        assert r["entity_id"] in {x["entity_id"] for x in subject["entities"]},r
        assert r["topic_id"] in BY_ID
        assert r["status"]=="VERIFIED" and r["verification_method"]=="MANUAL_AUTHORITATIVE_SOURCE_REVIEW"
        assert r["sources"] and all(x.startswith("https://") for x in r["sources"])
        assert all(p["url"] in r["sources"] and p["locator"] for p in r["provenance"])
    assert {r["knowledge_id"] for r in rows}<={r["knowledge_id"] for r in load_typed_claims()}

@pytest.mark.parametrize("question,contains",[
 ("Giới thiệu cuộc đời và sự nghiệp Nguyễn Du","Tố Như"),
 ("Giới thiệu đóng góp của Nguyễn Trãi đối với văn hóa Việt Nam","chữ Hán"),
 ("Giới thiệu lịch sử và kiến trúc đình làng Đình Bảng","1736"),
 ("Giới thiệu lịch sử, ý nghĩa văn hóa của đền Hùng","Phong Châu"),
 ("Giới thiệu lịch sử và ý nghĩa của Văn Miếu – Quốc Tử Giám","1070"),
 ("Giới thiệu lễ hội Gióng ở Sóc Sơn","2010"),
 ("Giải thích tục thờ Mẫu Tam phủ của người Việt","2016"),
 ("Giới thiệu đặc điểm địa chất và cảnh quan vịnh Hạ Long","karst"),
 ("Phân tích đặc trưng kiến trúc thánh địa Mỹ Sơn","gạch nung"),
 ("Lịch sử Tràng An","30.000"),
 ("Lịch sử chùa Thiên Mụ","1601"),
 ("Nhà Nguyễn","1802"),
])
def test_real_shipped_claims_are_consumed_by_answer(question,contains,monkeypatch):
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH","0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH","0")
    r=ConversationIntelligenceEngine().answer(question)
    assert contains in r["answer"],r
    assert r["cognition"]["fulfilled"]>=1
    assert r["knowledge_evidence"] and all(x.get("entity_id") for x in r["knowledge_evidence"])

def test_hoi_an_script_has_content_but_not_false_duration(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    r=ConversationIntelligenceEngine().answer("Hãy viết bài thuyết minh 5 phút về phố cổ Hội An.")
    assert r["cognition"]["fulfilled"]==3
    assert not r["cognition"]["complete"]
    assert "chưa phải bài thuyết minh đầy đủ 5 phút" in r["answer"]

def test_seed_revision_revocation_and_missing_ledger(tmp_path,monkeypatch):
    import knowledge_layer as k
    monkeypatch.setattr(k,"VERIFIED_KNOWLEDGE_FILE",str(tmp_path/"ledger.jsonl"))
    k.load_typed_claims.cache_clear()
    try:
        before=k.load_typed_claims()
        assert len(before)>=40
        first=before[0]
        (tmp_path/"ledger.jsonl").write_text(json.dumps({**first,"status":"REVOKED","revision":2})+"\n")
        k.load_typed_claims.cache_clear()
        assert first["knowledge_id"] not in {x["knowledge_id"] for x in k.load_typed_claims()}
    finally: k.load_typed_claims.cache_clear()


def test_snapshot_reloads_automatically_and_index_is_reused(tmp_path,monkeypatch):
    import knowledge_layer as k
    import knowledge_cognition as c
    ledger=tmp_path/"ledger.jsonl"
    monkeypatch.setattr(k,"VERIFIED_KNOWLEDGE_FILE",str(ledger))
    k.load_typed_claims.cache_clear()
    try:
        before=k.load_typed_claims()
        assert before is k.load_typed_claims()
        idx=c._typed_index()
        assert idx is c._typed_index()
        first=before[0]
        ledger.write_text(json.dumps({**first,"status":"REVOKED","revision":2})+"\n",encoding="utf-8")
        after=k.load_typed_claims()
        assert after is not before
        assert first["knowledge_id"] not in {r["knowledge_id"] for r in after}
        new_idx=c._typed_index()
        assert new_idx is not idx and new_idx is c._typed_index()
        assert first["knowledge_id"] not in {r["knowledge_id"] for r in new_idx[1].get((first["entity_id"],first["topic_id"]),())}
    finally:
        k.load_typed_claims.cache_clear()
