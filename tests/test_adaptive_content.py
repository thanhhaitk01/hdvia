from adaptive_content import adaptive_content
from tests.test_journey_issue59 import journey_client


def test_exact_subject_scopes_exclude_private_fields_and_unreviewed_sources():
    result = {
        "intent": "GENERAL_QA",
        "intents": ["WEATHER", "ROUTE"],
        "data_status": "PARTIAL",
        "subjects": [{"name": "Điểm thử", "entity_id": "internal:a", "entity_type": "DESTINATION"}],
        "cognition": {"action": "LOOKUP", "coverage": [
            {"entity_id": "internal:a", "topic_id": "topic:09", "label": "Lịch sử", "status": "AVAILABLE"},
            {"entity_id": "internal:a", "topic_id": "topic:05", "label": "Văn hóa", "status": "CONFLICT"},
        ]},
        "knowledge_evidence": [
            {"entity_id": "internal:a", "claim_key": "topic:09", "status": "VERIFIED", "fact": "Tư liệu thử.",
             "source_urls": ["https://example.invalid/verified", "https://private@example.invalid/rejected"]},
            {"entity_id": "internal:a", "claim_key": "topic:05", "status": "PENDING", "fact": "Không công bố.",
             "source_urls": ["https://example.invalid/hidden"]},
        ],
        "central_nervous_system": {"trace": "secret"},
    }
    payload = adaptive_content(result, {"weather": {"Điểm thử": [{"date": "2030-01-01"}]}})
    assert payload["kind"] == "DESTINATION_PROFILE"
    assert payload["subjects"] == [{"type": "DESTINATION", "label": "Điểm thử"}]
    history, culture, weather, route = payload["sections"]
    assert history["facts"] == [{"text": "Tư liệu thử.", "source_refs": [0]}]
    assert culture["state"] == "CONFLICT" and "facts" not in culture
    assert weather["state"] == "FORECAST" and route["state"] == "MISSING"
    assert payload["sources"] == [{"url": "https://example.invalid/verified"}]
    assert "internal:a" not in str(payload) and "secret" not in str(payload)
    archived = adaptive_content(result, {}, archived=True)
    assert archived["state"] == "ARCHIVED" and archived["sources"] == []
    assert "facts" not in archived["sections"][0]


def test_unverified_script_is_not_returned_as_an_ai_narration():
    for state, archived, expected in [
        ("SOURCE_EXCERPT", False, "MISSING"),
        ("CONTROLLED_NARRATIVE", True, "MISSING"),
        ("CONTROLLED_NARRATIVE", False, "DRAFT"),
    ]:
        result = {"intent": "GUIDE_SCRIPT", "cognition": {"guide_quality": {
            "synthesis_state": state, "narrative": ["Lời dẫn thử."], "quick_notes": ["Ghi nhớ thử."],
        }}}
        script, = adaptive_content(result, {}, archived=archived)["sections"]
        assert script["state"] == expected
        assert ("paragraphs" in script) == (expected == "DRAFT")


def test_departure_authorization_binds_session_original_journey_and_date():
    from chat_context import issue_departure_proposal, valid_departure_proposal

    token = issue_departure_proposal("fixture-secret", 13, 2, 7, "2035-06-14")
    assert valid_departure_proposal("fixture-secret", token, 13, 2, 7, "2035-06-14")
    assert not valid_departure_proposal("fixture-secret", token, 99, 2, 7, "2035-06-14")
    assert not valid_departure_proposal("fixture-secret", token, 13, 3, 7, "2035-06-14")
    assert not valid_departure_proposal("fixture-secret", token, 13, 2, 8, "2035-06-14")
    assert not valid_departure_proposal("fixture-secret", token, 13, 2, 7, "2035-06-15")


def test_private_narration_is_idempotent_private_and_deleted_with_account(journey_client):
    from contextlib import closing
    from hashlib import sha256
    import hmac
    from uuid import uuid4

    import app as hdvia

    client = hdvia.app.test_client()
    with closing(hdvia.db()) as conn:
        first = conn.execute("SELECT id FROM users WHERE email=?", ("journey-59@example.invalid",)).fetchone()["id"]
        second = conn.execute(
            "INSERT INTO users(name,email,created_at) VALUES(?,?,?) RETURNING id",
            ("QA độc lập", "qa2@example.invalid", hdvia.now()),
        ).fetchone()["id"]
        conn.commit()

    def sign_in(uid):
        with client.session_transaction() as session:
            session.update(uid=uid, session_version=1)
        return hmac.new(hdvia.app.secret_key.encode(), f"hdvia-csrf:{uid}".encode(), sha256).hexdigest()

    token = sign_in(first)
    draft = {"draft_id": str(uuid4()), "version_id": str(uuid4()), "title": "Bản thử",
             "body": "Nội dung thử nghiệm riêng tư."}
    endpoint = "/api/v1/narration/drafts"
    assert client.post(endpoint, json=draft).status_code == 400
    for _ in range(2):
        assert client.post(endpoint, json=draft, headers={"X-CSRF-Token": token}).status_code == 200
    revised = {**draft, "body": "Bản thử đã chỉnh sửa."}
    assert client.post(endpoint, json=revised, headers={"X-CSRF-Token": token}).status_code == 409
    revised["version_id"] = str(uuid4())
    assert client.post(endpoint, json=revised, headers={"X-CSRF-Token": token}).status_code == 200
    view = "/kinh-nghiem/thuyet-minh/" + draft["draft_id"]
    own = client.get(view)
    assert own.status_code == 200 and own.headers["Cache-Control"] == "no-store"
    assert draft["body"] in own.text and revised["body"] in own.text
    edit = {"csrf_token": token, "version_id": str(uuid4()), "body": "Mở lại và chỉnh sửa."}
    assert client.post(view, data=edit).status_code == 303
    assert client.post(view, data=edit).status_code == 303
    assert edit["body"] in client.get(view).text
    edit["csrf_token"] = sign_in(second)
    assert client.get(view).status_code == 404
    assert client.post(view, data=edit).status_code == 404
    assert hdvia.delete_account(first)
    with closing(hdvia.db()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM narration_drafts WHERE user_id=?", (first,)).fetchone()[0] == 0


def test_knowledge_contribution_requires_verified_guide(journey_client):
    from contextlib import closing
    from hashlib import sha256
    import hmac

    import app as hdvia

    with closing(hdvia.db()) as conn:
        uid = conn.execute("SELECT id FROM users WHERE email=?", ("journey-59@example.invalid",)).fetchone()["id"]
        conn.execute("UPDATE users SET role='GUIDE' WHERE id=?", (uid,))
        conn.execute(
            "INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(?,?,?)",
            (uid, "GUIDE", "PENDING"),
        )
        conn.commit()
    client = hdvia.app.test_client()
    with client.session_transaction() as session:
        session.update(uid=uid, session_version=1)
    consent = hmac.new(hdvia.app.secret_key.encode(), f"hdvia-csrf:{uid}".encode(), sha256).hexdigest()
    form = {"csrf_token": consent, "title": "Kinh nghiệm thử", "content": "Nội dung tổng hợp dùng để thử kiểm duyệt."}
    assert client.get("/kinh-nghiem").status_code == 200
    assert client.post("/kinh-nghiem/viet", data=form).status_code == 403
    with closing(hdvia.db()) as conn:
        conn.execute("UPDATE user_identity_profiles SET verification_status='VERIFIED' WHERE user_id=?", (uid,))
        conn.commit()
    assert client.post("/kinh-nghiem/viet", data=form).status_code == 302
    with closing(hdvia.db()) as conn:
        post = conn.execute("SELECT id,status FROM knowledge_posts WHERE user_id=?", (uid,)).fetchone()
    assert post["status"] == "PENDING_REVIEW"
    assert client.get("/kinh-nghiem/" + str(post["id"])).status_code == 404
