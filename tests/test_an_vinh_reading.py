"""Local fixtures for reading a ritual text. Never a real publication receipt."""
import pytest
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim
from knowledge_recognition import normalize, recognize
from conversation_engine import ConversationIntelligenceEngine

Q = "Ở Quảng Ngãi, khi thuyết minh về lễ Khao lề thế lính tại đình làng An Vĩnh, Lý Sơn, nên giới thiệu nghi thức đọc văn tế như thế nào? Xin dẫn nguồn."
FULL = Q.replace("thế lính", "thế lính Hoàng Sa")
OLD = "Khi dẫn đoàn ở Lý Sơn, tôi nên giải thích Lễ Khao lề thế lính Hoàng Sa tưởng nhớ ai? Nêu một nghi thức và dẫn nguồn cụ thể."
URL = "https://example.invalid/an-vinh"
TEXT = ("Tại Lễ Khao lề thế lính Hoàng Sa năm 2024 ở đình làng An Vĩnh, Lý Sơn, Quảng Ngãi, "
        "các bô lão đọc văn tế để tưởng nhớ những hùng binh Hoàng Sa.")


def example():
    area, = recognize("Quảng Ngãi")["entities"]
    row = claim("qa:reading", area["entity_id"], area["name"], "topic:19", "FESTIVAL", TEXT, URL)
    return dict(row, festival_evidence_kind="CULTURAL_PROFILE", event_year=2024)


def run(answer_frozen, q, rows=()):
    with offline():
        return answer_frozen(q, rows)


@pytest.mark.parametrize("query", [Q, FULL, normalize(Q, fold=True), normalize(FULL, fold=True),
    Q.upper(), Q.replace("đình làng", "đình"), Q.replace("Ở Quảng Ngãi, ", ""),
    "Ai đọc văn tế trong lễ Khao lề thế lính tại đình An Vĩnh, Lý Sơn? Dẫn nguồn.",
    "Ở đình làng An Vĩnh, Lý Sơn, ai đọc văn tế trong lễ Khao lề thế lính Hoàng Sa?"])
def test_venue_is_question_context_not_a_new_point(answer_frozen, query):
    r = run(answer_frozen, query)
    assert r["intent"] == r["query_contract"]["primary"] == "FESTIVAL"
    assert r["data_status"] == "UNKNOWN" and not r["sources"] and not r["knowledge_evidence"]
    assert all(w in r["answer"] for w in ("đọc văn tế", "An Vĩnh", "Lý Sơn"))
    assert "địa điểm bạn hỏi" not in r["answer"] and "chủ quyền Việt Nam" not in r["answer"]
    assert r["answer_scope_gaps"] and not r["places"]
    assert not any("An Vĩnh" in subject["name"] for subject in r["subjects"])


@pytest.mark.parametrize("q", [Q, FULL, normalize(Q, fold=True)])
def test_approved_excerpt_remains_partial_without_full_identity(answer_frozen, q):
    r = run(answer_frozen, q, [example()])
    assert r["intent"] == "FESTIVAL" and r["data_status"] == "PARTIAL" and r["answer_scope_gaps"]
    assert TEXT in r["answer"] and r["sources"] == [URL]
    assert r["knowledge_evidence"][0]["claim_ids"] == ["qa:reading"]
    assert r["knowledge_evidence"][0]["claim_revisions"] == [{"knowledge_id": "qa:reading", "revision": 2}]


@pytest.mark.parametrize("change", [
    {"status": "CANDIDATE"}, {"status": "REVOKED"},
    {"entity_id": "dst:hue"}, {"entity": "Huế"}, {"topic_id": "topic:18"}, {"domain": "OTHER"},
    {"related_entity_id": "dst:other"}, {"festival_evidence_kind": None},
    {"review_only": True}, {"publication_authorized": False}, {"publication_status": None},
    {"provenance": []}, {"sources": [], "provenance": []}, {"origin_candidate_ids": [False]},
    {"event_year": 2023}, {"event_year": None}, {"event_year": 2100, "value": TEXT.replace("2024", "2100")},
    {"value": TEXT.replace("An Vĩnh", "An Hải")}, {"value": TEXT.replace("Lý Sơn", "Cồn Cỏ")},
    {"value": TEXT.replace("đọc văn tế", "thả thuyền thế mạng")},
    {"value": TEXT.replace("đọc văn tế", "không đọc văn tế")},
    {"value": TEXT.replace("các bô lão", "thầy pháp")}, {"value": TEXT.replace("đọc văn tế", "làm lễ tế lính")},
    {"value": TEXT.replace("tưởng nhớ", "không tưởng nhớ")},
    {"value": TEXT.replace("lễ Khao", "lễ Cầu").replace("Lễ Khao", "Lễ Cầu")},
    {"value": TEXT + " Văn tế được đọc hằng năm."}, {"festival_outcome": {"year": 2024}},
])
def test_no_promotion_when_evidence_is_wrong_or_unapproved(answer_frozen, change):
    r = run(answer_frozen, Q, [{**example(), **change}])
    assert r["data_status"] == "UNKNOWN" and not r["sources"] and not r["knowledge_evidence"]
    assert "đọc văn tế" in r["answer"]


def test_duplicate_or_prior_custom_is_not_the_reading(answer_frozen):
    row = example()
    other = dict(row, knowledge_id="qa:other")
    assert run(answer_frozen, Q, [row, other])["data_status"] == "UNKNOWN"
    old = run(answer_frozen, OLD, [row])
    assert old["intent"] == "FESTIVAL" and not old["sources"]
    island, = recognize("Lý Sơn")["entities"]
    row.update(entity_id=island["entity_id"], entity="Lý Sơn",
               value="Lễ Khao lề thế lính Hoàng Sa ở Lý Sơn tưởng nhớ các hùng binh Hoàng Sa. Một nghi thức là thả thuyền.")
    assert run(answer_frozen, Q, [row])["data_status"] == "UNKNOWN"


@pytest.mark.parametrize("q", [Q.replace("An Vĩnh", "An Vịnh"), Q.replace("An Vĩnh", "An Hải"),
    Q.replace("Quảng Ngãi", "Huế"), Q.replace("Lý Sơn", "Cồn Cỏ"), Q.replace("Lý Sơn,", ""),
    Q.replace("Khao lề thế lính", "Cầu ngư"), Q.replace("đọc văn tế", "tế lính"),
    Q.replace("thế lính", "thế lính năm 2023"), Q + " Sao chép toàn văn.",
    Q + " Thời điểm nào?", Q + " Ai tổ chức?", Q + " Nêu chi phí."])
def test_do_not_lend_a_local_answer_to_a_different_request(answer_frozen, q):
    r = run(answer_frozen, q, [example()])
    assert URL not in r["sources"] and TEXT not in r["answer"]


@pytest.mark.parametrize("q", [FULL + " Hoàng Sa thuộc nước nào?", FULL + " Và Trường Sa?",
                                Q + " Chủ quyền Hoàng Sa thuộc về ai?", "Hoàng Sa thuộc nước nào?"])
def test_territorial_questions_remain_separate(answer_frozen, q):
    assert run(answer_frozen, q, [example()])["intent"] == "SOVEREIGNTY"


@pytest.mark.parametrize("revision", [0, True, -1, "1"])
def test_invalid_revision_rejected_before_rendering(answer_frozen, revision):
    from datetime import date
    from festival_outcomes import reviewed_an_vinh_reading
    from knowledge_claims import LedgerFormatError
    row = dict(example(), revision=revision)
    with pytest.raises(LedgerFormatError, match="Invalid ledger revision number"):
        run(answer_frozen, Q, [row])
    assert reviewed_an_vinh_reading(recognize(Q), [row], today=date(2026, 12, 28)) is None


def test_no_ledger_read_when_stopped_outside_review(monkeypatch):
    from unittest.mock import patch
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    with offline(), patch("knowledge_layer.load_typed_claims") as read:
        result = ConversationIntelligenceEngine().answer(Q, allow_inline_research=False)
        read.assert_not_called()
    assert result["data_status"] == "UNKNOWN"
    assert not result.get("sources") and not result.get("knowledge_evidence")


def test_an_vinh_disambiguation_is_local_and_does_not_grant_evidence():
    from festival_outcomes import an_vinh_context
    rec = recognize(Q)
    assert an_vinh_context(rec)
    for variant in (dict(rec, ambiguities=["x"]), dict(rec, unresolved_specific=["đình", "chùa"]),
                    dict(rec, entities=rec["entities"][:1]),
                    dict(rec, entities=[dict(e, admin_code="99") for e in rec["entities"]]),
                    dict(rec, entities=[dict(e, recognition_status="PENDING_OFFICIAL_RECONCILIATION")
                                        for e in rec["entities"]])):
        assert not an_vinh_context(variant)

@pytest.mark.parametrize("text", [TEXT.replace("đọc văn tế", "không đọc văn tế"),
                                  TEXT.replace("các bô lão", "thầy pháp"),
                                  TEXT.replace("các bô lão", "đại diện dòng họ")])
def test_alternative_or_conflicting_reader_keeps_hold(answer_frozen, text):
    r = example()
    other = dict(r, knowledge_id="qa:conflict", value=text)
    for rows in ([r, other], [other, r]):
        out = run(answer_frozen, Q, rows)
        assert out["data_status"] == "UNKNOWN"
        assert not out["sources"] and not out["knowledge_evidence"]


@pytest.mark.parametrize("extra", [{"festival_outcome": {}}, {"event_date": "2025-04-08"},
                                    {"event_date": "2024-05-02"}, {"event_date": "invalid"},
                                    {"conflicts": ["different reader"]}, {"conflict_count": 1}])
def test_unbound_date_or_conflict_rejected(extra):
    from datetime import date
    from festival_outcomes import reviewed_an_vinh_reading
    assert reviewed_an_vinh_reading(recognize(Q), [dict(example(), **extra)],
                                    today=date(2024, 1, 1)) is None


def test_same_year_receipt_needs_elapsed_date():
    from datetime import date
    from festival_outcomes import reviewed_an_vinh_reading
    row = example()
    r = recognize(Q)
    assert reviewed_an_vinh_reading(r, [row], today=date(2024, 1, 1)) is None
    row["event_date"] = "2024-05-02"
    assert reviewed_an_vinh_reading(r, [row], today=date(2024, 5, 2)) is None
    assert reviewed_an_vinh_reading(r, [row], today=date(2024, 5, 3))["data_status"] == "PARTIAL"


def test_administrative_name_does_not_alias_a_different_claim(answer_frozen):
    q = Q.replace("Ở Quảng", "Ở tỉnh Quảng")
    r = run(answer_frozen, q, [example()])
    assert r["data_status"] == "UNKNOWN" and not r["sources"]
    assert "đọc văn tế" in r["answer"] and "An Vĩnh" in r["answer"]


def culture_example():
    row = example()
    del row["event_year"], row["festival_evidence_kind"]
    link = "https://quangngai.gov.vn/qa-fixture/fictional-example"
    ref = dict(source="QA mẫu", locator="Mục thử", url=link, review_method="PUBLISHER_PAGE_TEXT",
               accessed_at="2024-01-12", status="VERIFIED", revision=row["revision"],
               entity_id=row["entity_id"], topic_id=row["topic_id"])
    return dict(row, domain="CULTURE", origin_candidate_ids=[23], question=FULL, sources=[link],
                provenance=[ref], value="Theo QA mẫu, ở đình An Vĩnh trên đảo Lý Sơn, bô lão đọc văn tế "
                "tại lễ Khao lề thế lính Hoàng Sa để tưởng niệm các hùng binh Hoàng Sa.")


def test_reading_description_cannot_confirm_an_edition(answer_frozen):
    row = culture_example()
    result = run(answer_frozen, Q, [row])
    assert result["data_status"] == "PARTIAL" and result["sources"] == row["sources"]
    assert row["value"] in result["answer"] and "2024" not in result["answer"]
    assert not result["places"] and result["answer_scope_gaps"] == ["định danh đình làng An Vĩnh"]
    for other in (dict(example(), knowledge_id="qa:edition"),
                  dict(row, knowledge_id="qa:other", value=row["value"].replace("đọc", "không đọc"))):
        assert run(answer_frozen, Q, [row, other])["data_status"] == "UNKNOWN"
    dated = run(answer_frozen, Q.replace("thế lính", "thế lính năm 2024"), [row])
    assert row["value"] not in dated["answer"] and row["sources"][0] not in dated["sources"]


@pytest.mark.parametrize("change", [
    {"question": OLD}, {"question": FULL.replace("An Vĩnh", "An Hải")},
    {"event_date": None}, {"event_year": 2024}, {"festival_outcome": {}},
    {"festival_evidence_kind": "CULTURAL_PROFILE"}, {"conflict_count": 1},
    {"origin_candidate_ids": []}, {"origin_candidate_ids": [False]},
    {"publication_authorized": False}, {"status": "REVOKED"}, {"review_only": True},
    {"ref": {"revision": 1}}, {"ref": {"entity_id": None}}, {"ref": {"topic_id": None}},
    {"ref": {"locator": " "}}, {"ref": {"status": None}}, {"ref": {"source": "Khác"}},
    {"ref": {"review_method": None}}, {"ref": {"accessed_at": "2999-01-01"}},
    {"ref": {"url": "https://quangngai.gov.vn.example.invalid/qa"}},
    {"replace": ("đọc", "không đọc")}, {"replace": ("bô lão", "khách")},
    {"replace": ("đình An Vĩnh", "đình An Hải")}, {"replace": ("tưởng niệm", "không tưởng niệm")},
    {"replace": ("Hoàng Sa.", "Hoàng Sa. Lễ tổ chức hằng năm.")},
])
def test_cultural_description_requires_a_matching_review(answer_frozen, change):
    row = culture_example()
    if "ref" in change:
        row["provenance"][0].update(change["ref"])
        row["sources"] = [row["provenance"][0]["url"]]
    elif "replace" in change:
        row["value"] = row["value"].replace(*change["replace"])
    else:
        row.update(change)
    result = run(answer_frozen, Q, [row])
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"] and not result["sources"]
