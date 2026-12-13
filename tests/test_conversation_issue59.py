import hashlib
import hmac
import socket

import pytest

from chat_context import read_context
from persistent_db import PersistentConnection


@pytest.fixture
def chat(monkeypatch, tmp_path):
    def offline(*args, **kwargs):
        raise OSError("Network disabled for conversation regression")

    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setattr(socket.socket, "connect_ex", offline)
    monkeypatch.setattr(socket.socket, "sendto", offline)
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    for key in ("VERCEL", "VERCEL_ENV", "HDVIA_AI_AUTO_ENRICH",
                "HDVIA_BETA3_COGNITION_PREVIEW", "HDVIA_COGNITIVE_PREVIEW"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")

    import app as hd

    monkeypatch.setattr(hd, "DB", str(tmp_path / "issue59.sqlite"))
    monkeypatch.setattr(hd, "persistent_db_connect", lambda path: PersistentConnection(path, backend="sqlite"))
    hd.init_db()

    def user(suffix):
        db = hd.db()
        uid = db.execute(
            "INSERT INTO users(name,email,password_hash,role,trust_level,status,created_at,session_version) "
            "VALUES (?,?,?,?,?,?,?,?)",
            ("Issue 59", f"issue59-{suffix}@example.invalid", "", "USER", "L1", "ACTIVE", hd.now(), 1),
        ).lastrowid
        db.commit()
        db.close()
        client = hd.app.test_client()
        with client.session_transaction() as session:
            session["uid"], session["session_version"] = uid, 1
        secret = hd.app.secret_key
        key = secret.encode() if isinstance(secret, str) else secret
        csrf = hmac.new(key, f"hdvia-csrf:{uid}".encode(), hashlib.sha256).hexdigest()

        def post(message, token=None):
            response = client.post("/api/v1/conversation",
                                   json={"message": message, "context_token": token},
                                   headers={"X-CSRF-Token": csrf})
            assert response.status_code == 200, response.get_json()
            payload = response.get_json()
            assert payload["ok"] is True and payload["answer"]
            return payload

        return uid, post

    return hd, user


@pytest.mark.parametrize("message, subject, kind, forbidden, entity_id, topic_id, claim_id, source_url", [
    ("Vua Gia Long là ai?", "Gia Long", "PERSON", "Hạ Long", "person:gia-long", "topic:15",
     "typed-v3:person:gia-long:topic:15",
     "https://baotanglichsu.vn/VI/Articles/3101/71301/nhung-kim-bao-djoi-vua-gia-long-1802-1819.html"),
    ("Bún bò Huế có nguồn gốc từ đâu?", "Bún bò Huế", "FOOD", "Cố đô", "food:bun-bo-hue", "topic:26/origin",
     "typed-v3:food:bun-bo-hue:topic:26/origin",
     "https://dsvh.gov.vn/tri-thuc-dan-gian-ve-bun-bo-hue-22234"),
])
@pytest.mark.parametrize("with_evidence", [False, True])
def test_named_non_geographic_subject_is_not_replaced(chat, monkeypatch, message, subject, kind,
                                                     forbidden, entity_id, topic_id, claim_id, source_url,
                                                     with_evidence):
    import knowledge_cognition
    hd, user = chat
    if not with_evidence:
        # Preserve the original missing-evidence contract, even when the
        # candidate now contains scoped approved claims for both subjects.
        claims = knowledge_cognition.load_typed_claims()
        monkeypatch.setattr(knowledge_cognition, "load_typed_claims",
                            lambda: tuple(c for c in claims if c.get("entity_id") != entity_id))
    uid, post = user("subject")
    response = post(message)
    assert subject in response["answer"]
    assert forbidden not in response["answer"]
    assert response["result"]["places"] == []
    evidence = response["result"]["knowledge_evidence"]
    if with_evidence:
        assert response["result"]["data_status"] == "VERIFIED"
        assert evidence
        assert all(row["entity_id"] == entity_id and row["claim_key"] == topic_id
                   and row["status"] == "VERIFIED" and row["claim_ids"]
                   and row["source_urls"] for row in evidence)
        assert any(claim_id in row["claim_ids"] and source_url in row["source_urls"]
                   for row in evidence)
    else:
        assert response["result"]["data_status"] == "UNKNOWN"
        assert evidence == []
    token = read_context(hd.app.secret_key, response["context_token"], uid, 1)
    assert token["subject_refs"][0]["entity_id"] == entity_id
    assert token["subject_refs"][0]["entity_type"] == kind
    followup = post("Lịch sử thì sao?", response["context_token"])
    assert subject in followup["answer"] and forbidden not in followup["answer"]


@pytest.mark.parametrize("message, expected", [
    ("Sơn Trà thuộc tỉnh nào?", "Bán đảo Sơn Trà"),
    ("Chùa Linh Ứng ở đâu?", "Chùa Linh Ứng Ngũ Hành Sơn"),
    ("Huếxyz", "chưa có đủ dữ liệu"),
])
def test_ambiguous_or_partial_name_stops_before_geodata(chat, message, expected):
    _, user = chat
    _, post = user("ambiguity")
    response = post(message)
    assert expected.casefold() in response["answer"].casefold()
    assert response["result"]["data_status"] == "UNKNOWN"
    assert response["result"]["places"] == []
    assert response["result"].get("knowledge_evidence") == []


def test_provider_hit_cannot_resolve_part_of_a_word(chat, monkeypatch):
    from conversation_engine import EntityResolver

    _, user = chat
    _, post = user("partial")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "1")
    monkeypatch.setattr(EntityResolver, "resolve", lambda *args: {
        "confidence": "HIGH", "canonical_name": "Huế", "wikidata": {"label": "Huế"},
    })
    result = post("Huếxyz")["result"]
    assert result["data_status"] == "UNKNOWN" and result["places"] == []


def test_scoped_comparison_does_not_borrow_unrelated_people_details(chat):
    _, user = chat
    _, post = user("comparison")
    response = post("So sánh dân số Hà Nội và TP.HCM năm 2025")
    assert "Hà Nội" in response["answer"] and "Hồ Chí Minh" in response["answer"]
    assert "cùng mốc, đơn vị và phạm vi" in response["answer"]
    assert response["result"]["data_status"] != "VERIFIED"
    assert response["result"]["cognition"]["action"] == "COMPARE"


def test_multi_part_response_marks_scope_and_gaps(chat):
    _, user = chat
    _, post = user("multi")
    result = post("Lịch sử, kiến trúc và giá vé Đại Nội Huế")["result"]
    assert result["data_status"] in {"UNKNOWN", "PARTIAL"}
    assert result["cognition"]["complete"] is False
    coverage = {row["label"]: row for row in result["cognition"]["coverage"]}
    assert {"Lịch sử", "Kiến trúc", "giá vé"} <= set(coverage)
    assert coverage["giá vé"]["status"] == "MISSING"
    assert "Đại Nội" in result["answer"] and "giá vé" in result["answer"]


def test_catalog_faq_keeps_uncited_claims_as_reference(chat):
    _, user = chat
    _, post = user("faq")
    result = post("Những câu hỏi du khách thường hỏi về Huế và cách HDV giải thích chính xác là gì?")["result"]
    assert result["data_status"] == "REFERENCE"
    assert result["knowledge_evidence"]
    assert all(row["status"] == "REFERENCE" and not row["source_urls"]
               for row in result["knowledge_evidence"])


def test_explicit_tour_and_day_followup_reuse_only_authorized_tour(chat):
    hd, user = chat
    uid, post = user("tour")
    _, other = user("other")
    created = post("Lập hành trình 3 ngày: Ngày 1 Hà Nội; Ngày 2 Ninh Bình; Ngày 3 Huế")
    assert [row["places"] for row in created["result"]["days"]] == [["Hà Nội"], ["Ninh Bình"], ["Huế"]]
    journey_id = created["workspace"]["journey_id"]
    token = created["context_token"]
    assert read_context(hd.app.secret_key, token, uid, 1)["journey_id"] == journey_id

    question = "Ngày 2 ở Ninh Bình mưa thì sao?"
    matched = post(question, token)
    assert matched["workspace"]["journey_id"] == journey_id
    assert matched["context_token"] == token
    assert "Ngày 2" in matched["answer"] and "giả định" in matched["answer"]
    assert len(matched["result"]["days"]) == 3

    conflict = post("Ngày 2 ở Huế mưa thì sao?", token)
    assert "chưa khớp" in conflict["answer"] and conflict["context_token"] == token
    assert not conflict["result"]["days"]

    new = post("Lập tour mới 2 ngày: Ngày 1 Đà Nẵng; Ngày 2 Hội An", token)
    assert new["workspace"]["journey_id"] not in {None, journey_id}
    assert [row["places"] for row in new["result"]["days"]] == [["Đà Nẵng"], ["Hội An"]]

    denied = other(question, token)
    assert not denied["result"] and not denied["context_token"]


@pytest.mark.parametrize("message, clarification", [
    ("Lập hành trình", "điểm xuất phát"),
    ("Lập lịch trình 3 ngày", "điểm xuất phát"),
    ("Lập lịch trình Sơn Trà 2 ngày", "Bán đảo Sơn Trà"),
])
def test_incomplete_tour_requests_ask_for_stops(chat, message, clarification):
    _, user = chat
    _, post = user("tour-input")
    payload = post(message)
    assert clarification in payload["answer"]
    assert not payload["result"].get("days") and not payload["result"].get("places")
    assert payload["workspace"]["journey_id"] is None

def test_independent_subject_refreshes_context_without_losing_open_tour(chat):
    hd, user = chat
    uid, post = user("separate-subject")
    created = post("Lập hành trình 2 ngày: Ngày 1 Hà Nội; Ngày 2 Ninh Bình")
    jid = created["workspace"]["journey_id"]
    assert jid
    food = post("Bún bò Huế có nguồn gốc từ đâu?", created["context_token"])
    state = read_context(hd.app.secret_key, food["context_token"], uid, 1)
    assert state["subjects"] == ["Bún bò Huế"]
    assert state["journey_id"] == jid
    assert not food["replace_workspace"]
    follow = post("Nguồn gốc thì sao?", food["context_token"])
    assert "Bún bò Huế" in follow["answer"]
    next_state = read_context(hd.app.secret_key, follow["context_token"], uid, 1)
    assert next_state["journey_id"] == jid
    scoped = post("Ngày 2 ở Ninh Bình mưa thì sao?", follow["context_token"])
    assert scoped["workspace"]["journey_id"] == jid
    assert "Ngày 2" in scoped["answer"]
