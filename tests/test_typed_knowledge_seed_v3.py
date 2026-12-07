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
    locked=json.loads((ROOT/"data/beta3_contract_lock.json").read_text())["seed_claim_identities"]
    assert len(locked)==40
    assert len(rows)>=len(locked)
    assert {(r["knowledge_id"],r["entity_id"],r["topic_id"]) for r in locked}<={(r["knowledge_id"],r["entity_id"],r["topic_id"]) for r in rows}
    assert len({r["knowledge_id"] for r in rows})==len(rows)
    assert len({(r["entity_id"],r["topic_id"]) for r in rows})==len(rows)
    for r in rows:
        subject=recognize(r["entity"])
        assert r["entity_id"] in {x["entity_id"] for x in subject["entities"]},r
        assert r["topic_id"] in BY_ID
        assert r["status"]=="VERIFIED" and r["verification_method"] in {"MANUAL_AUTHORITATIVE_SOURCE_REVIEW","AI_AUTHORITATIVE_SOURCE_REVIEW"}
        if r["verification_method"]=="AI_AUTHORITATIVE_SOURCE_REVIEW":
            assert r["human_approved"] is False and r["coverage_scope"] in {"SCOPED_LOCAL_EXAMPLE_WITHIN_CURRENT_PROVINCE","DATED_ADMINISTRATIVE_RESOLUTION_2025","DATED_LEGAL_ADMIN_HISTORY_2025","DATED_REGIONAL_PLAN_CONTEXT","DATED_HERITAGE_REGISTER_METADATA","DATED_STATISTICAL_INDICATOR","DATED_SPECIAL_MONUMENT_REGISTER_METADATA","DATED_TOURISM_POTENTIAL_PLAN","DATED_CONSERVATION_PLAN_METADATA"}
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


@pytest.mark.parametrize("question,entity_id,marker",[
    ("Giới thiệu lịch sử của Thành phố Đà Nẵng.","adm:48","Mỹ Sơn"),
    ("Giới thiệu di tích của Thành phố Đà Nẵng.","adm:48","1999"),
    ("Giới thiệu kiến trúc của Thành phố Đà Nẵng.","adm:48","khung gỗ"),
    ("Giới thiệu tín ngưỡng của Thành phố Đà Nẵng.","adm:48","Shiva"),
    ("Giới thiệu lịch sử của Thành phố Huế.","adm:46","1802"),
    ("Giới thiệu di tích của Thành phố Huế.","adm:46","1993"),
    ("Giới thiệu kiến trúc của Thành phố Huế.","adm:46","Ngự Bình"),
    ("Giới thiệu tín ngưỡng của Thành phố Huế.","adm:46","Nam Giao"),
    ("Giới thiệu lịch sử của Tỉnh Ninh Bình.","adm:37","30.000"),
    ("Giới thiệu địa chất của Tỉnh Ninh Bình.","adm:37","karst"),
    ("Giới thiệu di tích của Tỉnh Ninh Bình.","adm:37","2014"),
    ("Giới thiệu điểm du lịch của Tỉnh Ninh Bình.","adm:37","Hoa Lư"),
])
def test_phase2_scoped_provincial_claims_consumed(question,entity_id,marker,monkeypatch):
    for flag in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
        monkeypatch.setenv(flag,"0")
    r=ConversationIntelligenceEngine().answer(question)
    assert marker in r["answer"],r
    assert r["knowledge_evidence"]
    assert all(e["entity_id"]==entity_id for e in r["knowledge_evidence"])


def test_phase2_resolution_snapshot_has_23_complete_pairs_and_date_scope():
    from knowledge_cognition import _typed_value
    archive=json.loads((ROOT/"data/qa/phase2_coverage_v9.json").read_text(encoding="utf-8"))["population_snapshot"]["archived_legal_population_claims"]
    rows=[r for r in load_typed_claims() if r.get("coverage_scope")=="DATED_ADMINISTRATIVE_RESOLUTION_2025"]+archive
    assert len(rows)==46
    assert len({r["entity_id"] for r in rows})==23
    for r in rows:
        job={"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]}
        assert r["as_of"]=="2025-06-12"
        assert _typed_value(r,job,"2025")
        assert _typed_value(r,job,"2026")==""
        if r["topic_id"]=="topic:31/population_total":
            assert type(r["value"]) is int
            assert "không phải số dân hiện tại" in r["scope"]
            assert "2025-06-12" in _typed_value(r,job,"2025")

@pytest.mark.parametrize("name,expected",[
    ("Thành phố Đà Nẵng","2,9 triệu"),
    ("Tỉnh Ninh Bình","3,8 triệu"),
    ("Thành phố Hồ Chí Minh","13,8 triệu"),
])
def test_phase2_dated_population_actual_answer(name,expected,monkeypatch):
    for flag in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
        monkeypatch.setenv(flag,"0")
    r=ConversationIntelligenceEngine().answer(f"Dân số của {name} năm 2025 là bao nhiêu?")
    assert expected in r["answer"] and "2025" in r["answer"] and "Khoảng" in r["answer"],r
    assert "không phải số dân hiện tại" in r["answer"]


@pytest.mark.parametrize("question,entity,marker",[
    ("Giới thiệu di tích của Tỉnh Thanh Hóa.","adm:38","2011"),
    ("Giới thiệu kiến trúc của Tỉnh Thanh Hóa.","adm:38","phong thủy"),
    ("Giới thiệu lịch sử của Thành phố Hà Nội.","adm:01","thế kỷ XI"),
    ("Giới thiệu di tích của Thành phố Hà Nội.","adm:01","2010"),
    ("Giới thiệu địa chất của Tỉnh Quảng Trị.","adm:44","400 triệu"),
    ("Giới thiệu di tích của Tỉnh Quảng Trị.","adm:44","Hin Nam No"),
    ("Giới thiệu địa chất của Thành phố Quảng Ninh.","adm:22","karst"),
    ("Giới thiệu di tích của Thành phố Quảng Ninh.","adm:22","1994"),
    ("Giới thiệu biển đảo của Thành phố Hải Phòng.","adm:31","Cát Bà"),
    ("Giới thiệu di tích của Thành phố Hải Phòng.","adm:31","2023"),
])
def test_phase2_batch003_scoped_heritage_answer(question,entity,marker,monkeypatch):
    for flag in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
        monkeypatch.setenv(flag,"0")
    r=ConversationIntelligenceEngine().answer(question)
    assert marker in r["answer"],r
    assert r["knowledge_evidence"]
    assert all(e["entity_id"]==entity for e in r["knowledge_evidence"])


@pytest.mark.parametrize("question,entity,marker",[
    ("Giới thiệu âm nhạc của Thành phố Bắc Ninh.","adm:24","Quan họ"),
    ("Giới thiệu làng nghề của Thành phố Bắc Ninh.","adm:24","Đông Hồ"),
    ("Giới thiệu âm nhạc của Tỉnh Phú Thọ.","adm:25","2017"),
    ("Giới thiệu tín ngưỡng của Tỉnh Phú Thọ.","adm:25","2012"),
    ("Giới thiệu lễ hội của Tỉnh Phú Thọ.","adm:25","Giỗ Tổ"),
    ("Giới thiệu lễ hội của Tỉnh An Giang.","adm:91","2024"),
    ("Giới thiệu tín ngưỡng của Tỉnh An Giang.","adm:91","Bà Chúa Xứ"),
    ("Giới thiệu làng nghề của Tỉnh Khánh Hòa.","adm:56","Bàu Trúc"),
    ("Giới thiệu làng nghề của Tỉnh Lâm Đồng.","adm:68","Bình Đức"),
    ("Giới thiệu âm nhạc của Tỉnh Nghệ An.","adm:40","2014"),
    ("Giới thiệu âm nhạc của Tỉnh Hà Tĩnh.","adm:42","Ví, Giặm"),
])
def test_phase2_batch004_living_heritage(question,entity,marker,monkeypatch):
    for flag in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
        monkeypatch.setenv(flag,"0")
    r=ConversationIntelligenceEngine().answer(question)
    assert marker in r["answer"],r
    assert r["knowledge_evidence"]
    assert all(e["entity_id"]==entity for e in r["knowledge_evidence"])


@pytest.mark.parametrize("question,entity,marker",[
    ("Giới thiệu địa chất của Tỉnh Cao Bằng.","adm:04","Lũng Luông"),
    ("Giới thiệu sông ngòi, hồ của Tỉnh Cao Bằng.","adm:04","Thang Hen"),
    ("Giới thiệu làng nghề của Tỉnh Cao Bằng.","adm:04","Địa Trên"),
    ("Giới thiệu di tích của Tỉnh Điện Biên.","adm:11","2009"),
    ("Giới thiệu âm nhạc của Tỉnh Điện Biên.","adm:11","Xòe Thái"),
    ("Giới thiệu âm nhạc của Tỉnh Lai Châu.","adm:12","2021"),
    ("Giới thiệu âm nhạc của Tỉnh Sơn La.","adm:14","Xòe Thái"),
    ("Giới thiệu hang động của Tỉnh Lạng Sơn.","adm:20","Thẩm Khuyên"),
    ("Giới thiệu tín ngưỡng của Tỉnh Lạng Sơn.","adm:20","Bắc Lệ"),
    ("Giới thiệu ẩm thực của Thành phố Hà Nội.","adm:01","2328"),
    ("Giới thiệu ẩm thực của Thành phố Đà Nẵng.","adm:48","2327"),
    ("Giới thiệu ẩm thực của Tỉnh Ninh Bình.","adm:37","2326"),
])
def test_phase2_batch005_scope_and_food(question,entity,marker,monkeypatch):
    for flag in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
        monkeypatch.setenv(flag,"0")
    r=ConversationIntelligenceEngine().answer(question)
    assert marker in r["answer"],r
    assert r["knowledge_evidence"]
    assert all(e["entity_id"]==entity for e in r["knowledge_evidence"])


def test_phase2_bulk_matrix_has_all_23_topics_and_34_provinces_without_fake_completion():
    from knowledge_cognition import _typed_value
    matrix=json.loads((ROOT/"data/qa/phase2_bulk_23_topic_matrix.json").read_text(encoding="utf-8"))
    rows=matrix["records"]
    assert len(rows)==len({(r["entity_id"],r["topic_id"]) for r in rows})==782
    assert len({r["entity_id"] for r in rows})==34
    assert len({r["topic_id"] for r in rows})==23
    current={r["knowledge_id"]:r for r in load_typed_claims()}
    for item in rows:
        assert item["publication_authorized"] is False
        if item["knowledge_id"]:
            r=current[item["knowledge_id"]]
            assert r["entity_id"]==item["entity_id"]
            assert r["topic_id"].split("/")[0]==item["topic_id"]
            job={"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]}
            assert _typed_value(r,job,None)
            if r["topic_id"]=="topic:14":
                assert _typed_value(r,job,"2025")
                assert not _typed_value(r,job,"2026")
        else:
            assert item["state"]=="NEEDS_SOURCE_RESEARCH"
    assert matrix["summary"]=={"total":782,"with_scoped_seed":56,"needs_source_research":726,"full_coverage":0}

@pytest.mark.parametrize("question,entity,marker",[
    ("Giới thiệu triều đại của Thành phố Huế.","adm:46","1802"),
    ("Giới thiệu văn học của Tỉnh Hà Tĩnh.","adm:42","Truyện Kiều"),
    ("Giới thiệu kinh tế của Thành phố Đà Nẵng.","adm:48","định hướng"),
    ("Giới thiệu nông nghiệp của Tỉnh Cà Mau.","adm:96","tôm"),
    ("Giới thiệu giáo dục của Thành phố Hà Nội.","adm:01","1076"),
    ("Giới thiệu phong tục của Tỉnh Phú Thọ.","adm:25","tổ tiên"),
])
def test_phase2_bulk_seed_consumed_for_selected_topics(question,entity,marker,monkeypatch):
    for flag in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
        monkeypatch.setenv(flag,"0")
    r=ConversationIntelligenceEngine().answer(question)
    assert marker in r["answer"],r
    assert r["knowledge_evidence"]
    assert all(e["entity_id"]==entity for e in r["knowledge_evidence"])


def test_phase2_bulk_coverage_distinguishes_region_context_subtopic_and_depth():
    from knowledge_cognition import _typed_value
    audit=json.loads((ROOT/"data/qa/phase2_coverage_v2.json").read_text(encoding="utf-8"))
    assert len(audit["records"])==len({(r["entity_id"],r["topic_id"]) for r in audit["records"]})==1360
    assert len(audit["regional_memberships"])==34
    assert audit["legal_values_checked"]==46 and audit["legal_mismatches"]==0
    current={r["knowledge_id"]:r for r in load_typed_claims()}
    for item in audit["records"]:
        assert item["independent_depth_accepted"] is False
        for kid in item["knowledge_ids"]:
            r=current[kid]
            assert r["entity_id"]==item["entity_id"]
            assert r["topic_id"].split("/")[0]==item["topic_id"]
            if item["state"]=="REGIONAL_CONTEXT_ONLY":
                assert r["coverage_scope"]=="DATED_REGIONAL_PLAN_CONTEXT"
                assert "không phải kết quả" in r["value"]
                job={"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]}
                assert _typed_value(r,job,"2026") and not _typed_value(r,job,"2025")
    assert audit["coverage"]["REGIONAL_CONTEXT_ONLY"]==33
    assert audit["coverage"]["accepted"]==0

@pytest.mark.parametrize("name,code,marker",[
    ("Tỉnh Cao Bằng","04","610/QĐ-TTg"),
    ("Thành phố Hà Nội","01","612/QĐ-TTg"),
    ("Tỉnh Nghệ An","40","613/QĐ-TTg"),
    ("Tỉnh Gia Lai","52","614/QĐ-TTg"),
    ("Tỉnh Tây Ninh","80","615/QĐ-TTg"),
    ("Tỉnh Cà Mau","96","616/QĐ-TTg"),
])
def test_phase2_region_plan_actual_answer_is_not_realized_achievement(name,code,marker,monkeypatch):
    for flag in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
        monkeypatch.setenv(flag,"0")
    result=ConversationIntelligenceEngine().answer(f"Giới thiệu định hướng phát triển của {name}.")
    assert marker in result["answer"],result
    assert "không phải kết quả" in result["answer"]
    assert result["knowledge_evidence"]
    assert all(e["entity_id"]=="adm:"+code for e in result["knowledge_evidence"])


def test_phase2_batch008_source_scope_and_candidate_quarantine():
    from knowledge_cognition import _typed_value
    report=json.loads((ROOT/"data/qa/phase2_coverage_v3.json").read_text(encoding="utf-8"))
    current={r["knowledge_id"]:r for r in load_typed_claims()}
    assert len(report["records"])==1360
    assert len({(r["entity_id"],r["topic_id"]) for r in report["records"]})==1360
    assert len(report["batch_added"])==15
    for kid in report["batch_added"]:
        row=current[kid]
        assert row["human_approved"] is False
        assert _typed_value(row,{"entity":{"entity_id":row["entity_id"]},"facet":row["topic_id"]},None)
    assert len(report["candidate_records"])==3
    # Historical candidates must never leak their unverified payload into the
    # live warehouse. A later, independently sourced claim can fill the same
    # stable entity/topic slot without promoting that candidate.
    later=json.loads((ROOT/"data/qa/phase2_coverage_v7.json").read_text(encoding="utf-8"))
    selected={c["knowledge_id"]:c for c in later["conservation_snapshot"]["selected"]}
    for candidate in report["candidate_records"]:
        assert candidate["status"]=="CANDIDATE_REVIEW"
        kid=candidate["knowledge_id"]
        if kid not in current:
            continue
        row=current[kid]
        assert kid in selected and kid in later["batch_added"]
        assert row["status"]=="VERIFIED"
        assert row["evidence_grade"]=="AUTHORITATIVE_SOURCE_SCOPED"
        assert row["coverage_scope"]=="DATED_CONSERVATION_PLAN_METADATA"
        assert row["value"]!=candidate["value"]
        assert set(row["sources"]).isdisjoint(candidate["sources"])
        assert all(p["url"] not in candidate["sources"] for p in row["provenance"])
        assert row["human_approved"] is False
        assert row["as_of"]=="2024-11-08"
    assert report["coverage"]["accepted"]==0
    assert report["coverage"]["NEEDS_SOURCE_RESEARCH"]==1160

@pytest.mark.parametrize("question,entity,marker",[
    ("Giới thiệu kiến trúc của Tỉnh Tuyên Quang.","adm:08","Sà Phìn"),
    ("Giới thiệu điểm du lịch của Tỉnh Lào Cai.","adm:15","Fansipan"),
    ("Giới thiệu kiến trúc của Tỉnh Lâm Đồng.","adm:68","Đà Lạt"),
    ("Giới thiệu ẩm thực của Thành phố Cần Thơ.","adm:92","Bánh cống"),
    ("Giới thiệu hệ sinh thái của Thành phố Cần Thơ.","adm:92","Lung Ngọc Hoàng"),
])
def test_phase2_batch008_actual_answers(question,entity,marker,monkeypatch):
    for flag in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"):
        monkeypatch.setenv(flag,"0")
    result=ConversationIntelligenceEngine().answer(question)
    assert marker in result["answer"],result
    assert result["knowledge_evidence"]
    assert all(e["entity_id"]==entity for e in result["knowledge_evidence"])


def test_phase2_historical_register_metadata_scope():
    from knowledge_cognition import _typed_value
    report=json.loads((ROOT/"data/qa/phase2_coverage_v4.json").read_text(encoding="utf-8"))
    live={r["knowledge_id"]:r for r in load_typed_claims()}
    snapshot=json.loads((ROOT/"data/qa/phase2_heritage_candidates.json").read_text(encoding="utf-8"))
    assert len(report["records"])==1360
    source_rows={r["source_row"]:r for r in snapshot["records"]}
    for c in report["reconciled_register_cells"]:
        r=live[c["knowledge_id"]]
        assert r["coverage_scope"]=="DATED_HERITAGE_REGISTER_METADATA"
        assert r["human_approved"] is False and c["independent_accepted"] is False
        assert "không phải danh mục đầy đủ hiện nay" in r["value"]
        assert r["as_of"]=="2023-05-08"
        assert 1<=len(c["source_entries"])<=2
        for e in c["source_entries"]:
            prior=source_rows[e["source_row"]]
            assert prior["title"]==e["title"] and prior["decision"]==e["decision"]
            assert e["decision"] in r["value"]
            assert any(p["entity_id"]==r["entity_id"] for p in prior["province_links"])
        job={"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]}
        assert _typed_value(r,job,None)
        assert not _typed_value(r,job,"2026")
    assert len(report["reconciled_register_cells"])==103
    assert report["coverage"]["HISTORICAL_REGISTER_METADATA_ONLY"]==103
    assert report["coverage"]["NEEDS_SOURCE_RESEARCH"]==1057


def test_phase2_bulk_statistics_and_monument_register_scoped():
    from knowledge_cognition import _typed_value
    report=json.loads((ROOT/"data/qa/phase2_coverage_v5.json").read_text(encoding="utf-8"))
    assert len(report["records"])==1360
    assert len({(r["entity_id"],r["topic_id"]) for r in report["records"]})==1360
    assert len(report["statistics_snapshot"])==34
    from decimal import Decimal
    for r in report["statistics_snapshot"]:
        assert Decimal(r["index_percent"].replace(",","."))-100==Decimal(r["growth_percent"].replace(",","."))
    live={r["knowledge_id"]:r for r in load_typed_claims()}
    for kid in report["batch_added"]:
        r=live[kid]
        assert r["human_approved"] is False
        assert _typed_value(r,{"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]},None)
        assert not _typed_value(r,{"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]},"2026")
    assert report["coverage"]["NEEDS_SOURCE_RESEARCH"]==993
    assert report["coverage"]["accepted"]==0


def test_phase2_tourism_plan_and_statistical_quarantine():
    from knowledge_cognition import _typed_value
    report=json.loads((ROOT/"data/qa/phase2_coverage_v6.json").read_text(encoding="utf-8"))
    live={r["knowledge_id"]:r for r in load_typed_claims()}
    assert len(report["records"])==1360
    assert len(report["tourism_snapshot"]["rows"])==61
    assert len(report["population_candidates"])==11
    assert all(not r["publication_authorized"] for r in report["population_candidates"])
    for kid in report["batch_added"]:
        r=live[kid]
        assert r["coverage_scope"]=="DATED_TOURISM_POTENTIAL_PLAN"
        assert "không xác nhận đã được công nhận" in r["value"]
        assert not _typed_value(r,{"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]},"2026")
    assert report["coverage"]["NEEDS_SOURCE_RESEARCH"]==962
    assert report["coverage"]["accepted"]==0


def test_phase2_conservation_plan_preserves_dated_transition_scope():
    from knowledge_cognition import _typed_value
    report=json.loads((ROOT/"data/qa/phase2_coverage_v7.json").read_text(encoding="utf-8"))
    live={r["knowledge_id"]:r for r in load_typed_claims()}
    assert len(report["records"])==len({(r["entity_id"],r["topic_id"]) for r in report["records"]})==1360
    assert len(report["batch_added"])==30
    for cell in report["conservation_snapshot"]["selected"]:
        r=live[cell["knowledge_id"]]
        assert r["coverage_scope"]=="DATED_CONSERVATION_PLAN_METADATA"
        assert r["human_approved"] is False
        assert "không phải kiểm kê đầy đủ" in r["value"]
        assert all(e["status"]=="Chuyển tiếp" and not e["unresolved"] and r["entity_id"] in e["entity_ids"] for e in cell["entries"])
        job={"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]}
        assert _typed_value(r,job,"2024")
        assert not _typed_value(r,job,"2026")
    assert report["coverage"]["NEEDS_SOURCE_RESEARCH"]==932
    assert report["coverage"]["accepted"]==0


def test_phase2_entire_review_queue_partitions_coverage_and_resolves_population():
    from scripts.phase2_bulk_acquisition import build_plan
    plan=build_plan()
    report=json.loads((ROOT/"data/qa/phase2_coverage_v11.json").read_text(encoding="utf-8"))
    population=json.loads((ROOT/"data/qa/phase2_coverage_v6.json").read_text(encoding="utf-8"))["population_candidates"]
    key=lambda r:(r["entity_id"],r["topic_id"])
    gaps={key(r) for r in plan["tasks"]}
    depth={key(r) for r in plan["depth_review_tasks"]}
    assert len(gaps)==len(plan["tasks"])==890
    assert len(depth)==len(plan["depth_review_tasks"])==470
    assert not gaps & depth
    assert gaps | depth == {key(r) for r in report["records"]}
    assert plan["total_review_queue"]==1360
    assert plan["independent_accepted_cells"]==plan["verified_cells_added"]==0
    assert all(r["publication_authorized"] is False and r["source_bundle_ids"] for r in plan["tasks"]+plan["depth_review_tasks"])
    assert all(r["existing_knowledge_ids"] and r["review_requirements"] for r in plan["depth_review_tasks"])
    found={r["entity_id"]:r["population_candidate"] for r in plan["tasks"] if r["population_candidate"] is not None}
    assert plan["population_candidate_cells"]==len(found)==0
    assert all(r["publication_authorized"] is False for r in population)
    assert {r["entity_id"] for r in population} <= {r["entity_id"] for r in plan["depth_review_tasks"] if r["topic_id"]=="topic:31"}


def test_phase2_river_basin_batch_dated_scope():
    from knowledge_cognition import _typed_value
    report=json.loads((ROOT/"data/qa/phase2_coverage_v8.json").read_text(encoding="utf-8"))
    current={r["knowledge_id"]:r for r in load_typed_claims()}
    assert len(report["batch_added"])==10
    assert report["coverage"]["NEEDS_SOURCE_RESEARCH"]==922
    assert report["coverage"]["accepted"]==0
    for kid in report["batch_added"]:
        r=current[kid]
        assert r["topic_id"]=="topic:04" and r["coverage_scope"]=="DATED_REGIONAL_PLAN_CONTEXT"
        assert "không phải danh mục đầy đủ" in r["value"] and r["human_approved"] is False
        job={"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]}
        assert _typed_value(r,job,"2024") and not _typed_value(r,job,"2026")


def test_phase2_population_estimate_34_provinces_and_no_false_current_year():
    from knowledge_cognition import _typed_value
    report=json.loads((ROOT/"data/qa/phase2_coverage_v9.json").read_text(encoding="utf-8"))
    rows=[r for r in load_typed_claims() if r["topic_id"]=="topic:31/population_total" and r["entity_id"].startswith("adm:")]
    assert len(rows)==len({r["entity_id"] for r in rows})==34
    assert len(report["batch_added"])==11 and len(report["batch_updated"])==23
    snapshot={r["entity_id"]:r for r in report["population_snapshot"]["rows"]}
    for r in rows:
        assert r["value"]==snapshot[r["entity_id"]]["population_estimate"]
        job={"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]}
        shown=_typed_value(r,job,"2025")
        assert shown.startswith("Khoảng ") and "2025" in shown
        assert not _typed_value(r,job,"2026")
        assert "không phải số dân hiện tại" in shown


def test_phase2_geopark_scoped_evidence():
    report=json.loads((ROOT/"data/qa/phase2_coverage_v10.json").read_text(encoding="utf-8"))
    current={r["knowledge_id"]:r for r in load_typed_claims()}
    assert len(report["batch_added"])==12
    assert report["coverage"]["NEEDS_SOURCE_RESEARCH"]==899
    assert report["coverage"]["accepted"]==0
    for kid in report["batch_added"]:
        r=current[kid]
        assert r["coverage_scope"]=="SCOPED_LOCAL_EXAMPLE_WITHIN_CURRENT_PROVINCE"
        assert r["human_approved"] is False and "không đại diện toàn tỉnh" in r["value"]
        assert any(s.startswith("https://www.unesco.org/") for s in r["sources"])


def test_phase2_additional_basin_context_is_dated_and_bounded():
    from knowledge_cognition import _typed_value
    report=json.loads((ROOT/"data/qa/phase2_coverage_v11.json").read_text(encoding="utf-8"))
    current={r["knowledge_id"]:r for r in load_typed_claims()}
    assert len(report["batch_added"])==9
    assert report["coverage"]["NEEDS_SOURCE_RESEARCH"]==890
    assert report["coverage"]["accepted"]==0
    for kid in report["batch_added"]:
        r=current[kid]
        assert r["coverage_scope"]=="DATED_REGIONAL_PLAN_CONTEXT"
        assert r["topic_id"]=="topic:04" and r["human_approved"] is False
        assert "không phải danh mục đầy đủ" in r["value"]
        job={"entity":{"entity_id":r["entity_id"]},"facet":r["topic_id"]}
        assert _typed_value(r,job,r["as_of"][:4]) and not _typed_value(r,job,"2025")
