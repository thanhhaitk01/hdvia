import hashlib
import hmac
import json
import socket
import hashlib

import pytest

import knowledge_layer as knowledge
from knowledge_cognition import plan_query, synthesize
from knowledge_promotion_engine import KnowledgePromotionEngine
from knowledge_recognition import recognize


QA_URL = "https://example.invalid/reviewed-claim"
QA_VALUE = "Dữ kiện lịch sử giả lập dùng để kiểm tra thu hồi."


def reviewed_claim(**changes):
    return {"knowledge_id": "qa:withdrawal", "entity_id": "dst:my-son", "entity": "Mỹ Sơn",
            "domain": "HISTORY", "topic_id": "topic:09", "question": "Lịch sử Mỹ Sơn",
            "status": "VERIFIED", "revision": 1, "value": QA_VALUE,
            "sources": [QA_URL], "provenance": [{"source": "Fixture QA", "url": QA_URL, "locator": "Section 1"}],
            **changes}


def append_claims(path, *claims):
    with path.open("a", encoding="utf-8") as stream:
        for row in claims:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def test_revoke_current_revision_in_both_readers_and_warm_search(monkeypatch, tmp_path):
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(knowledge, "VERIFIED_KNOWLEDGE_FILE", path)
    claim = reviewed_claim(revision=2)
    append_claims(path, claim)

    def legacy_ids(rows):
        return {row.get("id") for row in rows}

    def publication_state():
        return (legacy_ids(knowledge.load_verified_knowledge()),
                legacy_ids(knowledge.exact_place_claims(["Mỹ Sơn"])),
                legacy_ids(knowledge.search_knowledge(claim["question"], limit=30)),
                {row["knowledge_id"] for row in knowledge.load_typed_claims()})

    claim_id = claim["knowledge_id"]
    assert all(claim_id in ids for ids in publication_state())
    append_claims(path, {"knowledge_id": claim_id, "revision": 3, "status": "REVOKED"}, claim)
    assert all(claim_id not in ids for ids in publication_state())


def test_unscoped_and_uncited_rows_stay_out_of_public_indexes(monkeypatch, tmp_path):
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(knowledge, "VERIFIED_KNOWLEDGE_FILE", path)
    append_claims(path,
                  reviewed_claim(knowledge_id="qa:unscoped", topic_id=None),
                  reviewed_claim(knowledge_id="qa:uncited", provenance=[]),
                  reviewed_claim(knowledge_id="qa:mismatch", sources=["https://example.invalid/other"]),
                  reviewed_claim(knowledge_id="qa:wrong-subject", provenance=[
                      {"source": "Fixture QA", "url": QA_URL, "locator": "Section 1", "entity_id": "dst:hue"},
                  ]),
                  reviewed_claim(knowledge_id="qa:held", publication_status="AWAITING_SCOPE_REVIEW"),
                  reviewed_claim(knowledge_id="qa:older", revision=1),
                  reviewed_claim(knowledge_id="qa:older", revision=2, status="CANDIDATE"))
    assert knowledge.load_verified_knowledge() == []
    assert all(not row["knowledge_id"].startswith("qa:") for row in knowledge.load_typed_claims())


def test_unversioned_withdrawal_also_overrides_seed_and_legacy_replay(monkeypatch, tmp_path):
    seed = tmp_path / "seed.json"
    ledger = tmp_path / "ledger.jsonl"
    claim = reviewed_claim(revision=4)
    seed.write_text(json.dumps({"records": [claim]}), encoding="utf-8")
    monkeypatch.setattr(knowledge, "TYPED_SEED_FILE", seed)
    monkeypatch.setattr(knowledge, "VERIFIED_KNOWLEDGE_FILE", ledger)
    append_claims(ledger, {"knowledge_id": "qa:unpublished", "status": "CANDIDATE"})
    assert claim["knowledge_id"] in {row["knowledge_id"] for row in knowledge.load_typed_claims()}

    unversioned_claim = {key: value for key, value in claim.items() if key != "revision"}
    append_claims(ledger, unversioned_claim, {"knowledge_id": claim["knowledge_id"], "status": "REVOKED"},
                  unversioned_claim)
    assert knowledge.load_typed_claims() == ()
    assert knowledge.load_verified_knowledge() == []


def test_research_retry_cannot_republish_a_revoked_claim(tmp_path):
    promoter = KnowledgePromotionEngine(tmp_path)
    row = reviewed_claim()
    task = {key: row[key] for key in ("entity_id", "entity", "domain", "topic_id", "question")}
    evidence = {"status": "VERIFIED", "selected": {"value": row["value"]}, "evidence": row["provenance"]}
    result = promoter.promote(task, evidence)
    assert result["promoted"] is True
    append_claims(promoter.path, {"knowledge_id": result["record"]["knowledge_id"],
                                  "revision": 2, "status": "REVOKED"})
    before = promoter.path.read_bytes()
    result = promoter.promote(task, evidence)
    assert result["promoted"] is False and result["reason"] == "REVOKED_REQUIRES_REVIEW"
    assert promoter.path.read_bytes() == before


def test_explicit_topic_review_updates_a_prior_unpublished_claim(monkeypatch, tmp_path):
    promoter = KnowledgePromotionEngine(tmp_path)
    monkeypatch.setattr(knowledge, "VERIFIED_KNOWLEDGE_FILE", promoter.path)
    row = reviewed_claim()
    task = {key: row[key] for key in ("entity_id", "entity", "domain", "question")}
    evidence = {"status": "VERIFIED", "selected": {"value": row["value"]}, "evidence": row["provenance"]}
    first = promoter.promote(task, evidence)["record"]
    assert first["topic_id"] is None and first["publication_status"] == "AWAITING_SCOPE_REVIEW"
    assert not knowledge.load_verified_knowledge()

    # Quarantine a torn tail until the known-good snapshot is restored.
    clean = promoter.path.read_bytes()
    with promoter.path.open("ab") as stream:
        stream.write(b'{"interrupted":')
    assert promoter.promote({**task, "topic_id": row["topic_id"]}, evidence)["reason"] == "LEDGER_UNAVAILABLE"
    assert not knowledge.load_verified_knowledge()
    promoter.path.write_bytes(clean)
    second = promoter.promote({**task, "topic_id": row["topic_id"]}, evidence)["record"]
    assert second["knowledge_id"] == first["knowledge_id"]
    assert second["revision"] == first["revision"] + 1
    assert second["publication_status"] == "APPROVED_FOR_PUBLICATION"
    assert knowledge.load_verified_knowledge()[0]["topic_id"] == row["topic_id"]


@pytest.mark.parametrize("damage", ["missing", "missing_manifest", "empty", "json", "utf8", "status", "revision",
                                    "conflict", "duplicate_key", "truncated_snapshot"])
def test_damaged_ledger_hides_seed_and_warmed_public_rows(tmp_path, monkeypatch, damage):
    seed, ledger = tmp_path / "seed.json", tmp_path / "release.jsonl"
    manifest = tmp_path / "release.jsonl.sha256"
    claim = reviewed_claim()
    seed.write_text(json.dumps({"records": [claim]}))
    append_claims(ledger, claim)
    manifest.write_text(hashlib.sha256(ledger.read_bytes()).hexdigest())
    monkeypatch.setattr(knowledge, "TYPED_SEED_FILE", seed)
    monkeypatch.setattr(knowledge, "PACKAGED_LEDGER", str(ledger))
    monkeypatch.setattr(knowledge, "VERIFIED_KNOWLEDGE_FILE", ledger)
    assert knowledge.load_typed_claims() and knowledge.load_verified_knowledge()
    clean_prefix = ledger.read_bytes()
    append_claims(ledger, {"knowledge_id": claim["knowledge_id"], "status": "REVOKED", "revision": 2})
    manifest.write_text(hashlib.sha256(ledger.read_bytes()).hexdigest())
    assert not knowledge.load_typed_claims()
    ledger.write_bytes(clean_prefix)
    if damage == "missing":
        ledger.unlink()
    elif damage == "missing_manifest":
        manifest.unlink()
    elif damage == "empty":
        ledger.write_bytes(b"")
    elif damage != "truncated_snapshot":
        bad = {
            "json": b'{"interrupted":\n',
            "utf8": b'{"bad":"\xff"}\n',
            "status": b'{"knowledge_id":"qa:x","revision":2,"status":"REVKOED"}\n',
            "revision": b'{"knowledge_id":"qa:x","revision":0,"status":"REVOKED"}\n',
            "conflict": json.dumps({**claim, "status": "REVOKED"}).encode() + b"\n",
            "duplicate_key": b'{"knowledge_id":"qa:x","status":"REVOKED","status":"VERIFIED"}\n',
        }[damage]
        ledger.write_bytes(clean_prefix + bad)
        # A matching checksum cannot override record-level validation.
        manifest.write_text(hashlib.sha256(ledger.read_bytes()).hexdigest())
    for _ in range(2):
        assert not knowledge.load_typed_claims()
        assert not knowledge.load_verified_knowledge()
        assert all(row.get("id") != claim["knowledge_id"] for row in knowledge.search_knowledge(claim["question"]))


def test_worker_rechecks_revocations_and_invalid_ledgers(tmp_path):
    from continuous_learning_worker import _verified_current_for_task

    promoter = KnowledgePromotionEngine(tmp_path)
    promoter.path.parent.mkdir(parents=True)
    claim = reviewed_claim()
    assert not _verified_current_for_task(claim, tmp_path)
    append_claims(promoter.path, claim)
    assert _verified_current_for_task(claim, tmp_path)
    append_claims(promoter.path, {"knowledge_id": claim["knowledge_id"], "status": "REVOKED", "revision": 2})
    assert not _verified_current_for_task(claim, tmp_path)
    with promoter.path.open("ab") as stream:
        stream.write(b'{"interrupted":')
    assert not _verified_current_for_task(claim, tmp_path)


def test_synthesized_catalog_context_is_reference_only():
    query = "So sánh tổng quan Huế và Đà Nẵng"
    result = synthesize(plan_query(query, recognize(query), "DESTINATION"))
    assert result["data_status"] == "REFERENCE"
    assert not result["cognition"]["complete"]
    assert result["knowledge_evidence"]
    assert all(row["status"] == "REFERENCE" and not row["source_urls"] for row in result["knowledge_evidence"])


def test_conversation_removes_revoked_claim_and_labels_uncited_faq(monkeypatch, tmp_path):
    def deny_network(*args, **kwargs):
        raise AssertionError("network is disabled for this regression")

    monkeypatch.setattr(socket.socket, "connect", deny_network)
    monkeypatch.setattr(socket.socket, "connect_ex", deny_network)
    monkeypatch.setattr(socket.socket, "sendto", deny_network)
    monkeypatch.setattr(socket, "getaddrinfo", deny_network)
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", "0")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "0")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    import app as hd
    import knowledge_self_healing

    monkeypatch.setattr(knowledge_self_healing, "CACHE", tmp_path / "smart-cache.json")

    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(knowledge, "VERIFIED_KNOWLEDGE_FILE", ledger)
    # Use a dedicated fixture seed so the independent reviewed Mỹ Sơn history
    # in the repository cannot mask the test's published claim.
    monkeypatch.setattr(knowledge, "TYPED_SEED_FILE", tmp_path / "empty-seed.json")
    claim = reviewed_claim()
    append_claims(ledger, claim)
    monkeypatch.setattr(hd, "DB", str(tmp_path / "qa.sqlite"))
    hd.init_db()
    db = hd.db()
    user_id = db.execute(
        "INSERT INTO users(name,phone,email,password_hash,role,trust_level,status,created_at,session_version) VALUES(?,?,?,?,?,?,?,?,?)",
        ("Synthetic QA", "", "qa-ledger@example.invalid", "", "USER", "L1", "ACTIVE", hd.now(), 1),
    ).lastrowid
    db.commit()
    db.close()
    csrf = hmac.new(hd.app.secret_key.encode(), f"hdvia-csrf:{user_id}".encode(), hashlib.sha256).hexdigest()
    client = hd.app.test_client()
    with client.session_transaction() as session:
        session.update(uid=user_id, session_version=1)

    def ask(query):
        res = client.post("/api/v1/conversation", json={"message": query}, headers={"X-CSRF-Token": csrf})
        assert res.status_code == 200, res.get_json()
        return res.get_json()["result"]

    result = ask(claim["question"])
    assert QA_VALUE in result["answer"]
    assert any(row.get("claim_ids") == [claim["knowledge_id"]] and row["source_urls"] == [QA_URL]
               for row in result["knowledge_evidence"])
    append_claims(ledger, {"knowledge_id": claim["knowledge_id"], "revision": 2, "status": "REVOKED"})
    result = ask(claim["question"])
    assert QA_VALUE not in result["answer"]
    assert all(claim["knowledge_id"] not in row.get("claim_ids", []) for row in result["knowledge_evidence"])

    faq = ask("Những câu hỏi du khách thường hỏi về Huế và cách HDV giải thích chính xác là gì?")
    assert "Gợi ý hỏi đáp" in faq["answer"]
    assert faq["data_status"] == "REFERENCE"
    assert faq["knowledge_evidence"] and all(row["status"] == "REFERENCE" for row in faq["knowledge_evidence"])


def test_reviewed_subject_live_revision_and_scope(monkeypatch):
    from answer_recovery import reviewed_subject, _subject_index
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    monkeypatch.setenv("HDVIA_ANSWER_RECOVERY", "1")
    rec = dict(purpose="LOOKUP", entities=[dict(entity_id="rec:qa", name="Sơn La", is_geographic=True)],
               unresolved_specific=["bảo tàng"])
    row = reviewed_claim(entity_id="rec:qa", entity="Sơn La", topic_id="topic:18", domain="CULTURE",
                         origin_candidate_ids=[1], publication_authorized=True,
                         publication_status="APPROVED_FOR_PUBLICATION",
                         question="Giới thiệu về Bảo tàng Sơn La ở Sơn La?")
    rows = (row,)
    index = _subject_index(rows)
    assert _subject_index(rows) is index
    for q in ("Thông tin về Bảo tàng Sơn La tại Sơn La?",
              "Bạn có thể giới thiệu về Bảo tàng Sơn La ở Sơn La được không?",
              "Nói đôi nét về Bảo tàng Sơn La ở Sơn La"):
        result = reviewed_subject(q, rec, lambda: rows)
        assert result["answer"] == QA_VALUE and result["sources"] == [QA_URL]
        assert result["knowledge_evidence"][0]["claim_revisions"][0]["revision"] == 1
    rows = (dict(row, revision=2, value="Updated"),)
    assert reviewed_subject(q, rec, lambda: rows)["answer"] == "Updated"
    for invalid in ((), (row, row), (dict(row, status="REVOKED"),),
                    (dict(row, entity_id="other"),), (dict(row, publication_authorized=False),),
                    (dict(row, provenance=[]),), (dict(row, topic_id="topic:03"),)):
        assert reviewed_subject(q, rec, lambda: invalid) is None
    def forbidden():
        raise AssertionError("Query should not read ledger")
    for wrong in ("Giá vé Bảo tàng Sơn La ở Sơn La?", "Giới thiệu về Bảo tàng Sơn La ở Huế",
                  "Giới thiệu về Bảo tàng Sơn La ở Sơn La hôm nay", "Thông tin về Sơn La"):
        assert reviewed_subject(wrong, rec, forbidden) is None
    assert reviewed_subject(q, dict(rec, ambiguities=[1]), forbidden) is None
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    assert reviewed_subject(q, rec, forbidden) is None


def test_reviewed_inscription_scoped_to_province():
    from answer_recovery import select_heritage_inscription
    url = "https://whc.unesco.org/en/list/1358"
    eid = "rec:13a136a0b4f20e3604ed"
    row = reviewed_claim(knowledge_id="whc:unesco-1358:inscription", entity_id=eid,
                         entity="Thành nhà Hồ", heritage_subject="Thành nhà Hồ",
                         topic_id="topic:16/inscription", domain="HERITAGE_INSCRIPTION",
                         publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
                         value="Thành nhà Hồ được UNESCO ghi danh Di sản thế giới năm 2011.",
                         sources=[url], provenance=[dict(source="UNESCO", url=url, locator="Date")])
    rec = dict(purpose="LOOKUP", entities=[dict(entity_id=x, is_geographic=True)
                                          for x in (eid, "rec:2fa6d438d79eb4403b39")])
    q = "Thành nhà Hồ ở Thanh Hóa được UNESCO ghi danh vào năm nào?"
    result = select_heritage_inscription(q, rec, [row])
    assert result["answer"] == row["value"] and result["sources"] == [url]
    for wrong in (q.replace("Thanh Hóa", "Huế"), q.replace("ghi danh", "xây dựng")):
        assert select_heritage_inscription(wrong, rec, [row]) is None
    for rows in ([row, row], [dict(row, status="REVOKED")], [dict(row, provenance=[])]):
        assert select_heritage_inscription(q, rec, rows) is None


@pytest.mark.parametrize("q", [
    "Hát Xoan ở Phú Thọ gắn với không gian diễn xướng và nghi lễ nào?",
    "Ở Phú Thọ, Hát Xoan gắn với nghi lễ và không gian diễn xướng ra sao?",
    "Hát Xoan tại Phú Thọ có nghi lễ và không gian diễn xướng thế nào?",
])
def test_performance_context_requires_both_facets(monkeypatch, q):
    from answer_recovery import reviewed_performance_context
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    monkeypatch.setenv("HDVIA_ANSWER_RECOVERY", "1")
    rec = dict(purpose="LOOKUP", entities=[dict(entity_id="rec:qa", name="Phú Thọ", is_geographic=True)])
    value = "Không gian diễn xướng hát Xoan tại A. Hát Xoan gắn với nghi lễ B."
    row = reviewed_claim(entity_id="rec:qa", entity="Phú Thọ", domain="CULTURE", topic_id="topic:18",
                         value=value, publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION")
    assert reviewed_performance_context(q, rec, lambda: [row])["answer"] == value
    for bad in (dict(value=value.split(".")[0]), dict(entity_id="other"), dict(publication_authorized=False),
                dict(value=value.replace("Hát Xoan", "Hát khác")), dict(provenance=[])):
        assert reviewed_performance_context(q, rec, lambda: [dict(row, **bad)]) is None
    assert reviewed_performance_context(q.replace("Phú Thọ", "Huế"), rec, lambda: [row]) is None
    for unscoped in ("Hát Xoan gắn với nghi lễ và không gian diễn xướng nào?",
                     "Ở Huế, Hát Xoan tại Phú Thọ gắn với nghi lễ và không gian diễn xướng nào?"):
        assert reviewed_performance_context(unscoped, rec, lambda: [row]) is None


def test_ledger_diagnostic_reuses_only_the_same_revision(tmp_path):
    good = (None, ('{"revision": 1}',))
    unavailable = (str(tmp_path / "missing-ledger"), "MISSING")
    reader = knowledge._read_ledger
    reader.cache_clear()
    try:
        for revision, status in ((good, "LEDGER_VIEW_AVAILABLE"),
                                 (good, "LEDGER_VIEW_AVAILABLE"),
                                 (unavailable, "LEDGER_UNAVAILABLE")):
            with knowledge.knowledge_read_scope():
                knowledge._request_ledger.get().append(revision)
                reader(revision)
                assert knowledge.request_knowledge_diagnostic()["state"] == status
                assert knowledge.request_knowledge_diagnostic()["state"] == status
        assert reader.cache_info().misses == 2
    finally:
        reader.cache_clear()


def test_selfqa_routes_missing_inputs_without_changing_results():
    from self_qa_loop import investigation_queue
    row = dict(entity_name="A", query="Q", expected_domain="HISTORY", evidence_layer="STABLE_KNOWLEDGE",
               input_trace={"ledger": "LEDGER_UNAVAILABLE"}, ok=False)
    rows = [row, dict(row, input_trace={"evidence_count": 1, "status": "PARTIAL"}),
            dict(row, evidence_layer="MEDIA_REVIEW"),
            dict(row, evidence_layer="DYNAMIC_OR_OPERATIONAL", expected_domain="ROUTE",
                 input_trace={"route": "ENDPOINT_COORDINATES_UNAVAILABLE"})]
    result = investigation_queue(rows)
    assert set(result["counts"]) == {"COMPARE_WITH_AUTHORIZED_WEB_BEFORE_RESEARCH",
                                     "CHECK_MISSING_FACETS", "CHECK_MEDIA_IDENTITY_LICENSE_AND_DATE",
                                     "CHECK_ENDPOINT_COORDINATES"}
    assert len(result["items"]) == len(rows)
    assert all(not item["publication_authorized"] for item in result["items"])
    assert all(not item["ok"] for item in rows)


def test_festival_alternatives_keep_independent_culture_requests():
    from knowledge_cognition import _facets
    for query in ("Lễ hội hoặc sự kiện văn hóa nào gắn với Huế?",
                  "Su kien van hoa hay le hoi nao tai Da Nang?",
                  "Hà Nội có lễ hội hay sự kiện văn hóa nào?"):
        facets = _facets(query)
        assert "topic:19" in facets and "topic:18" not in facets
    for query in ("Văn hóa và lễ hội tại Huế", "Lễ hội và sự kiện văn hóa tại Huế",
                  "Lễ hội hoặc sự kiện văn hóa tại Huế; giới thiệu thêm về văn hóa Huế"):
        assert {"topic:18", "topic:19"} <= set(_facets(query))
    assert "topic:18" in _facets("Giá trị văn hóa, phong tục và nghề truyền thống tại Huế là gì?")


def test_reference_inscription_queries_accept_current_scoped_claims():
    from answer_recovery import _HERITAGE, select_heritage_inscription
    from self_qa_loop import UNESCO_INSCRIPTION_CASES

    for case_id, (name, year, url, question) in UNESCO_INSCRIPTION_CASES.items():
        _, entity_id, _, _ = _HERITAGE[name.casefold()]
        claim = reviewed_claim(knowledge_id=f"whc:{case_id}:inscription", entity_id=entity_id,
                               entity=name, heritage_subject=name, topic_id="topic:16/inscription",
                               domain="HERITAGE_INSCRIPTION", publication_authorized=True,
                               publication_status="APPROVED_FOR_PUBLICATION", sources=[url],
                               value=f"{name} được UNESCO ghi danh Di sản thế giới năm {year}.",
                               provenance=[dict(source="UNESCO", url=url, locator="Date")])
        recognized = dict(purpose="LOOKUP", entities=[dict(entity_id=entity_id, is_geographic=True)])
        result = select_heritage_inscription(question, recognized, [claim])
        assert result is not None, case_id
        assert result["answer"] == claim["value"] and result["sources"] == [url]


def test_non_inscription_unesco_question_does_not_open_reviewed_ledger():
    from answer_recovery import select_heritage_inscription

    def unexpected_read():
        raise AssertionError("An unrelated question reached the inscription ledger")

    rec = dict(purpose="LOOKUP", entities=[dict(entity_id="dst:my-son", is_geographic=True)])
    for question in ("UNESCO có những chương trình nào?",
                     "Thánh địa Mỹ Sơn ở Huế được UNESCO ghi danh vào năm nào?",
                     "Thánh địa Mỹ Sơn được xây dựng vào năm nào?"):
        assert select_heritage_inscription(question, rec, unexpected_read) is None


def test_legacy_inscription_parent_index_requires_the_exact_property(monkeypatch):
    import conversation_engine as engine
    from selfqa_feedback_loop import offline
    from unittest.mock import Mock

    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    url = "https://whc.unesco.org/en/list/948"
    claim = reviewed_claim(knowledge_id="whc:unesco-948:inscription", entity_id="rec:a88e364283ff0feb5bd6",
                           entity="Phố cổ Hội An", heritage_subject="Phố cổ Hội An", topic_id="topic:16/inscription",
                           domain="HERITAGE_INSCRIPTION", publication_authorized=True,
                           publication_status="APPROVED_FOR_PUBLICATION", sources=[url],
                           value="Phố cổ Hội An được UNESCO ghi danh Di sản thế giới năm 1999.",
                           provenance=[dict(source="UNESCO", url=url, locator="Date")])
    load_claims = Mock(return_value=[claim])
    monkeypatch.setattr(knowledge, "load_typed_claims", load_claims)
    answer = engine.ConversationIntelligenceEngine().answer
    q = "Phố cổ Hội An được UNESCO ghi danh Di sản thế giới năm nào?"
    with offline():
        assert answer(q, allow_inline_research=False)["answer"] == claim["value"]
        for variant in (q.replace("Phố cổ Hội An", "Hội An"),
                        q.replace("Phố cổ Hội An", "Phố cổ Hội An ở Huế")):
            result = answer(variant, allow_inline_research=False)
            assert result["data_status"] == "UNKNOWN"
            assert not result["knowledge_evidence"]
        load_claims.reset_mock()
        monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "0")
        result = answer(q, allow_inline_research=False)
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
        load_claims.assert_not_called()


@pytest.mark.parametrize("question,missing", [
    ("Thành nhà Hồ ở Huế được UNESCO ghi danh năm nào?", "năm UNESCO ghi danh"),
    ("Thành nhà Hồ ở Thanh Hóa được UNESCO ghi danh vào năm nào?", "năm UNESCO ghi danh"),
    ("Hát Xoan ở Huế gắn với không gian diễn xướng và nghi lễ nào?", "không gian diễn xướng và nghi lễ"),
    ("Ở Huế, Hát Xoan gắn với nghi lễ và không gian diễn xướng ra sao?", "không gian diễn xướng và nghi lễ"),
    ("Lịch sử Phú Xuân trước năm 1802", "giai đoạn lịch sử"),
])
def test_specific_missing_request_does_not_fall_back_to_another_fact(monkeypatch, question, missing):
    from conversation_engine import ConversationIntelligenceEngine

    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["data_status"] == "UNKNOWN"
    assert result["answer_scope_gaps"] == [missing]
    assert not result["knowledge_evidence"]


def test_clean_registry_answers_keep_dated_catalogue_status(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine

    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file")
    result = ConversationIntelligenceEngine().answer("Vị trí chính xác của Đà Nẵng là ở đâu?")
    assert result["data_status"] == "REFERENCE"
    assert any(source.startswith("Vietnam Province Catalog ") for source in result["sources"])


@pytest.mark.parametrize("value", [
    "https://example.invalid\\elsewhere/file", "https://example.invalid:99999/file",
    "https://example.invalid:8443/file", "https://user:pw@example.invalid/file",
    "https://example.invalid/f\x01act", "http://example.invalid/path",
])
def test_claim_source_rejects_browser_parser_disagreement(value):
    from knowledge_claims import public_source_url
    assert not public_source_url(value)


def test_ledger_diagnostics_distinguish_no_access_missing_and_empty(monkeypatch, tmp_path):
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file")
    monkeypatch.setattr(knowledge, "VERIFIED_KNOWLEDGE_FILE", str(tmp_path / "missing"))
    with knowledge.knowledge_read_scope():
        assert knowledge.request_knowledge_diagnostic()["detail"] == "NO_LEDGER_ACCESS"
        assert knowledge.load_typed_claims() == ()
        assert knowledge.request_knowledge_diagnostic()["detail"] == "PACKAGED_INPUT_MISSING"
    monkeypatch.setattr(knowledge, "postgres_enabled", lambda: True)
    monkeypatch.setattr(knowledge, "configured_postgres",
                        lambda: type("Ledger", (), {"snapshot": staticmethod(lambda: ())})())
    with knowledge.knowledge_read_scope():
        assert knowledge.load_typed_claims() == ()
        assert knowledge.request_knowledge_diagnostic()["detail"] == "EMPTY_CURRENT_VIEW"


def test_landmark_in_unconfirmed_province_requests_clarification():
    from conversation_engine import ConversationIntelligenceEngine

    result = ConversationIntelligenceEngine().answer(
        "Kiến trúc cầu ngói Thanh Toàn ở Hà Nội đặc sắc thế nào?", allow_inline_research=False)
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
    assert result["scope_resolution"]["state"] == "UNRESOLVED_IDENTITY"
    assert "Thủ đô" not in result["answer"]


@pytest.mark.parametrize(("case_id","topic"), [
    ("hue-festival-culture", "topic:19"), ("bridge-overview", "overview"),
    ("bridge-locality-architecture", "topic:27"), ("coastal-community-evidence", "topic:17"),
])
def test_source_review_cases_retrieve_exact_synthetic_claim(monkeypatch, case_id, topic):
    from conversation_engine import ConversationIntelligenceEngine
    from qa.release_reference_cases import CASES

    case = CASES[case_id]
    engine = ConversationIntelligenceEngine()
    entity, = engine.recognition(case.question)["entities"]
    claim = reviewed_claim(entity_id=entity["entity_id"], entity=entity["name"], question=case.question,
                           domain=case.intent, topic_id=topic, publication_authorized=True,
                           publication_status="APPROVED_FOR_PUBLICATION", origin_candidate_ids=[1])
    rows = (claim,)
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    monkeypatch.setattr("conversation_engine._published_cognition_enabled", lambda: True)
    monkeypatch.setattr("conversation_engine.shared_knowledge_authority", lambda: True)
    monkeypatch.setattr("knowledge_cognition.shared_knowledge_authority", lambda: True)
    monkeypatch.setattr("knowledge_cognition.load_typed_claims", lambda: rows)
    monkeypatch.setattr("knowledge_layer.load_typed_claims", lambda: rows)
    expected_value = QA_VALUE
    if case_id == "hue-festival-culture":
        for metadata in ({}, {"festival_evidence_kind": "CULTURAL_PROFILE"},
                         {"verification_scope": "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY"}):
            rows = (dict(claim, **metadata),)
            negative = engine.answer(case.question, allow_inline_research=False)
            assert negative["data_status"] == "UNKNOWN"
            assert QA_VALUE not in negative["answer"] and not negative["knowledge_evidence"]
        expected_value = "Lễ hội Ngày Mẫu gắn với văn hóa Huế."
        claim = dict(claim, value=expected_value, festival_evidence_kind="CULTURAL_PROFILE")
        rows = (claim,)
    result = engine.answer(case.question, allow_inline_research=False)
    assert expected_value in result["answer"] and result["data_status"] == "VERIFIED"
    assert result["knowledge_evidence"][0]["entity_id"] == claim["entity_id"]
    assert result["knowledge_evidence"][0]["source_urls"] == [QA_URL]
    if case_id == "hue-festival-culture":
        rows = (dict(claim, status="REVOKED", revision=claim["revision"] + 1),)
        revoked = engine.answer(case.question, allow_inline_research=False)
        assert revoked["data_status"] == "UNKNOWN"
        assert expected_value not in revoked["answer"] and not revoked["knowledge_evidence"]

    if case_id == "coastal-community-evidence":
        rows = (dict(claim, topic_id="topic:31", question="Cơ cấu dân cư Đà Nẵng"),)
        result = engine.answer(case.question, allow_inline_research=False)
        assert result["data_status"] == "UNKNOWN" and QA_VALUE not in result["answer"]


def test_festival_outcome_cannot_use_an_announced_programme(monkeypatch):
    from unittest.mock import Mock
    from conversation_engine import ConversationIntelligenceEngine
    from qa.frozen_answer_scope import stopped_review_scope

    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    plan = reviewed_claim(knowledge_id="qa:festival-programme", entity_id="dst:hue", entity="Huế",
                          domain="FESTIVAL", topic_id="topic:19", question="Lễ hội ở Huế có chương trình nào?",
                          value="Chương trình lễ hội mẫu ở Huế dự kiến có buổi trưng bày.",
                          publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION")
    ledger, store = Mock(), Mock()
    ledger.snapshot.return_value = (json.dumps(plan),)
    store.current_many.return_value = {}
    monkeypatch.setattr(knowledge, "configured_postgres", lambda: ledger)
    engine = ConversationIntelligenceEngine()
    upcoming = Mock(return_value={"answer": plan["value"], "data_status": "PARTIAL",
                                  "confidence": "MEDIUM", "sources": [QA_URL], "knowledge_evidence": []})
    monkeypatch.setattr("reviewed_event_notices.answer_upcoming", upcoming)
    with stopped_review_scope(ledger, store):
        outcome = engine.answer("Lễ hội ở Huế đã tổ chức những hoạt động gì?", allow_inline_research=False)
        assert outcome["intent"] == "CURRENT_EVENTS"
        assert outcome["data_status"] == "UNKNOWN" and not outcome["knowledge_evidence"]
        assert "sau sự kiện" in outcome["answer"]
        assert plan["value"] not in outcome["answer"]
        upcoming.assert_not_called()
        announced = engine.answer("Lễ hội sắp tới ở Huế gồm hoạt động gì?", allow_inline_research=False)
        assert announced["data_status"] == "PARTIAL" and announced["answer"] == plan["value"]
        upcoming.assert_called_once()
        for question, intent in (
            ("Lễ hội ở Huế có nghi lễ truyền thống nào?", "FESTIVAL"),
            ("Lễ hội sắp tới ở Huế gồm hoạt động gì?", "CURRENT_EVENTS"),
            ("Lễ hội ở Huế đang diễn ra có hoạt động gì?", "CURRENT_EVENTS"),
        ):
            assert engine._primary_intent(question, engine.detect_intents(question)) == intent
