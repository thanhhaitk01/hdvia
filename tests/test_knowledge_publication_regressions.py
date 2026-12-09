import hashlib
import hmac
import json
import socket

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

    # A bad trailing write must not invalidate the reviewed revision.
    with promoter.path.open("ab") as stream:
        stream.write(b'{"interrupted":')
    second = promoter.promote({**task, "topic_id": row["topic_id"]}, evidence)["record"]
    assert second["knowledge_id"] == first["knowledge_id"]
    assert second["revision"] == first["revision"] + 1
    assert second["publication_status"] == "APPROVED_FOR_PUBLICATION"
    assert knowledge.load_verified_knowledge()[0]["topic_id"] == row["topic_id"]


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
