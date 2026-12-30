from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image


@pytest.fixture
def hdvia(tmp_path, monkeypatch):
    import app as hd
    from persistent_db import PersistentConnection

    monkeypatch.setattr(hd, "database_url", lambda: "")
    monkeypatch.setattr(hd, "_runtime_initialized", False)
    # Keep the exam-window schema cache keyed to this fixture's actual database.
    monkeypatch.setattr(hd, "DB", str(tmp_path / "qa.sqlite"))
    monkeypatch.setattr(hd, "persistent_db_connect", lambda path: PersistentConnection(path, backend="sqlite"))
    for name in ("VERCEL", "VERCEL_ENV", "HDVIA_ADMIN_EMAIL", "HDVIA_DEMO_ADMIN_PASSWORD", "HDVIA_AUTOMATION_STOP", "HDVIA_NATIVE_CRON_ENABLED", "CRON_SECRET"):
        monkeypatch.delenv(name, raising=False)
    hd.init_db()
    connection = hd.db()
    try:
        for uid, role in ((1, "SUPER_ADMIN"), (2, "ADMIN"), (3, "USER"), (4, "USER")):
            connection.execute("INSERT INTO users(id,name,email,role,created_at) VALUES(?,?,?,?,?)",
                               (uid, f"QA {uid}", f"qa-{uid}@example.invalid", role, hd.now()))
        connection.commit()
    finally:
        connection.close()
    return hd


def _client(hdvia, uid):
    client = hdvia.app.test_client()
    with client.session_transaction() as browser:
        browser["uid"] = uid
        browser["session_version"] = 1
    return client


def _token(hdvia, uid):
    with hdvia.app.test_request_context():
        hdvia.session["uid"] = uid
        return hdvia.csrf_token()


def test_admin_status_uses_local_reads_and_sanitizes_job_fields(hdvia, monkeypatch):
    password_marker = "QA-sensitive-value-" + uuid4().hex
    connection = hdvia.db()
    try:
        connection.execute("INSERT INTO knowledge_update_jobs(question,status,last_error,created_at,updated_at) VALUES(?,?,?,?,?)",
                           (password_marker, password_marker, password_marker, hdvia.now(), hdvia.now()))
        cur = connection.execute("INSERT INTO knowledge_update_jobs(question,status,created_at,updated_at) VALUES(?,?,?,?)",
                                 (password_marker, "CANDIDATE", hdvia.now(), hdvia.now()))
        connection.execute("INSERT INTO knowledge_candidates(job_id,question,payload_json,created_at,updated_at) VALUES(?,?,?,?,?)",
                           (cur.lastrowid, password_marker, "{}", hdvia.now(), hdvia.now()))
        connection.commit()
    finally:
        connection.close()
    user = _client(hdvia, 3)
    admin = _client(hdvia, 2)
    for path in ("/quan-tri", "/quan-tri/ket-noi", "/quan-tri/hoc-hoi-cap-nhat", "/admin/knowledge/learning-status"):
        assert user.get(path).status_code == 403
        response = admin.get(path)
        assert response.status_code == 200 and password_marker not in response.get_data(as_text=True)
    dashboard = admin.get("/quan-tri").get_data(as_text=True)
    assert "Tự động hóa đang tạm dừng theo cấu hình" in dashboard
    assert "HOLD_PERSISTENT_POSTGRES" in dashboard
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    assert "Cấu hình cho phép tự động hóa" in admin.get("/quan-tri").get_data(as_text=True)
    status = admin.get("/admin/knowledge/learning-status").json
    assert status["backend"] == "sqlite"
    assert status["jobs"] == {"CANDIDATE": 1, "UNKNOWN": 1}
    assert status["candidates"] == {"CANDIDATE": 1}
    assert status["last_success_at"] is not None
    assert status["adaptive_memory"] == {"state": "NOT_OBSERVED"}

    connection = hdvia.db()
    try:
        connection.execute("DROP TABLE knowledge_candidates")
        connection.commit()
    finally:
        connection.close()
    response = admin.get("/admin/knowledge/learning-status")
    assert response.status_code == 503 and response.json["state"] == "HOLD_QUEUE_UNAVAILABLE"
    assert admin.get("/quan-tri/hoc-hoi-cap-nhat").status_code == 503


def test_persistence_distinguishes_local_missing_and_failed_config(hdvia, monkeypatch):
    client = hdvia.app.test_client()
    path = "/api/v1/auth/persistence"
    local = client.get(path)
    assert local.status_code == 200 and local.json["backend"] == "sqlite" and not local.json["persistent"]
    monkeypatch.setenv("VERCEL", "1")
    missing = client.get(path)
    assert missing.status_code == 503 and missing.json["status"] == "NOT_CONFIGURED"
    monkeypatch.setattr(hdvia, "database_url", lambda: "synthetic-configured")

    def db_fault():
        raise RuntimeError("QA private connection details")

    monkeypatch.setattr(hdvia, "db", db_fault)
    failed = client.get(path)
    assert failed.status_code == 503 and failed.json["status"] == "HOLD_STORAGE_UNAVAILABLE"
    assert failed.json["configured"] and not failed.json["persistent"]
    assert "QA private connection details" not in failed.get_data(as_text=True)


def test_account_registration_and_guide_review_lifecycle(hdvia):
    email = "qa-guide@example.invalid"
    password = uuid4().hex
    applicant = hdvia.app.test_client()
    applicant.get("/dang-ky?role=guide")
    with applicant.session_transaction() as browser:
        signup_token = browser["csrf_token"]
    signup = {"csrf_token": signup_token, "name": "QA Guide", "email": email, "password": password,
              "accept_policies": "1", "accept_privacy": "1", "role": "guide"}
    response = applicant.post("/dang-ky", data=signup)
    assert response.status_code == 302 and response.location == "/tai-khoan/xac-minh-huong-dan-vien"
    with applicant.session_transaction() as browser:
        uid = browser["uid"]
    assert applicant.get(response.location).status_code == 200
    assert applicant.get("/dang-xuat").status_code == 302
    assert applicant.get(response.location).status_code == 302
    applicant.get("/dang-nhap")
    with applicant.session_transaction() as browser:
        login_token = browser["csrf_token"]
    assert applicant.post("/dang-nhap", data={"csrf_token": login_token, "email": email, "password": password}).status_code == 302

    image = BytesIO()
    Image.new("RGB", (90, 40), "navy").save(image, "PNG")
    image.seek(0)
    upload = applicant.post(response.location, data={"csrf_token": _token(hdvia, uid), "card_number": "QA-CARD",
                            "card_type": "Nội địa", "card_image": (image, "qa.png")})
    assert upload.status_code == 302
    connection = hdvia.db()
    appid = connection.execute("SELECT id FROM guide_applications WHERE user_id=?", (uid,)).fetchone()["id"]
    connection.close()
    active_review = f"/quan-tri/huong-dan-vien/{appid}"
    admin = _client(hdvia, 2)
    assert applicant.get(active_review + "/anh").status_code == 403
    assert admin.get(active_review + "/anh").headers["Cache-Control"] == "private, no-store"
    assert admin.post(active_review, data={"action": "APPROVE"}).status_code == 400
    data = {"csrf_token": _token(hdvia, 2), "action": "invalid"}
    assert admin.post(active_review, data=data).status_code == 400
    data.update(action="APPROVE")
    assert admin.post(active_review, data=data).status_code == 302
    assert admin.post(active_review, data=data).status_code == 409
    assert applicant.get("/tai-khoan").status_code == 302

    def check_identity(expected):
        connection = hdvia.db()
        try:
            found = connection.execute("""SELECT role,verification_status,session_version FROM users
                JOIN user_identity_profiles ON users.id=user_id WHERE users.id=?""", (uid,)).fetchone()
            assert tuple(found) == expected
        finally:
            connection.close()

    check_identity(("GUIDE", "VERIFIED", 2))
    assert admin.post(active_review, data={**data, "action": "NEED_MORE_INFORMATION", "review_status": "APPROVED"}).status_code == 302
    check_identity(("USER", "PENDING", 3))
    assert admin.post(active_review, data={**data, "action": "REJECT", "review_status": "NEED_MORE_INFORMATION"}).status_code == 302
    check_identity(("USER", "REJECTED", 4))

    connection = hdvia.db()
    try:
        connection.execute("UPDATE users SET status='SUSPENDED' WHERE id=?", (uid,))
        connection.commit()
    finally:
        connection.close()
    applicant.get("/dang-ky")
    with applicant.session_transaction() as browser:
        signup["csrf_token"] = browser["csrf_token"]
    duplicate = applicant.post("/dang-ky", data=signup)
    assert duplicate.status_code == 302 and duplicate.location.startswith("/dang-nhap")
    with applicant.session_transaction() as browser:
        assert not browser.get("uid")


def test_admin_cannot_delete_or_review_protected_accounts(hdvia, monkeypatch):
    ordinary_admin = _client(hdvia, 2)
    super_admin = _client(hdvia, 1)
    assert ordinary_admin.get("/quan-tri/khoa-api").status_code == 403
    assert super_admin.get("/quan-tri/khoa-api").status_code == 200
    monkeypatch.setattr(hdvia, "issue_key", lambda _: ("qa-only-one-time-key", "qa-only-digest"))
    assert ordinary_admin.post("/quan-tri/khoa-api", data={"csrf_token": _token(hdvia, 2)}).status_code == 403
    issuance = super_admin.post("/quan-tri/khoa-api", data={"csrf_token": _token(hdvia, 1), "display": "1", "name": "QA"})
    assert issuance.status_code == 200 and issuance.headers["Cache-Control"] == "private, no-store"
    assert "qa-only-one-time-key" in issuance.get_data(as_text=True)
    listing = super_admin.get("/quan-tri/khoa-api").get_data(as_text=True)
    assert "qa-only-one-time-key" not in listing and "qa-only-digest" not in listing
    data = {"csrf_token": _token(hdvia, 2), "action": "APPROVE"}
    assert ordinary_admin.post("/admin/users/1/delete", data=data).status_code == 403
    assert ordinary_admin.post("/admin/users/99/delete", data=data).status_code == 404
    connection = hdvia.db()
    try:
        guide = connection.execute("""INSERT INTO guide_applications(user_id,card_number,card_type,card_image,created_at)
            VALUES(1,'QA-CARD','QA','',?)""", (hdvia.now(),)).lastrowid
        partner = connection.execute("""INSERT INTO partner_applications(user_id,account_type,organization_name,contact_name,created_at)
            VALUES(1,'HOTEL','QA','QA',?)""", (hdvia.now(),)).lastrowid
        connection.commit()
    finally:
        connection.close()
    assert ordinary_admin.post(f"/admin/guides/{guide}", data=data).status_code == 403
    assert ordinary_admin.post(f"/admin/doi-tac/{partner}", data=data).status_code == 403


def test_partner_application_review_preserves_current_identity(hdvia):
    member = _client(hdvia, 3)
    application = {"csrf_token": _token(hdvia, 3), "account_type": "HOTEL",
                   "organization_name": "QA Hotel", "contact_name": "QA Contact", "area": "QA Area"}
    assert member.post("/partner/apply", data=application).status_code == 302
    assert member.post("/partner/apply", data=application).status_code == 302
    connection = hdvia.db()
    try:
        rows = connection.execute("SELECT id FROM partner_applications WHERE user_id=3").fetchall()
        assert len(rows) == 1
        appid = rows[0]["id"]
    finally:
        connection.close()
    admin = _client(hdvia, 2)
    assert admin.post(f"/admin/doi-tac/{appid}", data={"csrf_token": _token(hdvia, 2), "action": "APPROVE"}).status_code == 302
    connection = hdvia.db()
    try:
        identity = connection.execute("""SELECT role, account_type, verification_status FROM users
            JOIN user_identity_profiles ON user_id=id WHERE id=3""").fetchone()
        assert tuple(identity) == ("PARTNER", "HOTEL", "VERIFIED")
    finally:
        connection.close()


def test_national_learning_summary_handles_unlinked_and_version_changes(hdvia, monkeypatch):
    import json
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "a" * 40)
    private = "QA-private-" + uuid4().hex
    connection = hdvia.db()
    try:
        for index, state in enumerate(("ONLINE_VERIFIED", "ONLINE_VERIFIED", "TRACE_OK", "PENDING",
                                       "ONLINE_ANSWER_ONLY", "RECHECK_FAILED", private, None)):
            payload = dict(origin="national_practice", claim_id="qa:claim:" + str(index),
                           retest=dict(state=state, sha=("b" if index == 1 else "a") * 40,
                                       revision=1, observed=private))
            connection.execute("""INSERT INTO knowledge_candidates(question,payload_json,status,created_at,updated_at)
                VALUES(?,?,?,?,?)""", (private, json.dumps(payload), "APPROVED" if state else "CANDIDATE",
                                       "2026-12-25T01:00:00+00:00", hdvia.now()))
        for payload in ("{", '{"origin":"other"}'):
            connection.execute("""INSERT INTO knowledge_candidates(question,payload_json,created_at,updated_at)
                VALUES(?,?,?,?)""", (private, payload, "2026-12-24T01:00:00+00:00", hdvia.now()))
        connection.commit()
    finally:
        connection.close()
    admin = _client(hdvia, 2)
    status = admin.get("/admin/knowledge/learning-status").json
    assert status["last_success_at"] == "2026-12-25T01:00:00Z"
    n = status["national"]
    assert (n["total"], n["unlinked"], n["candidates"], n["approved"]) == (8, 8, 1, 7)
    assert sum(n["retests"].values()) == 7 and n["retests"]["UNKNOWN"] == 1
    assert n["verified_on_version"] == 1 and n["retests"]["ONLINE_VERIFIED"] == 2
    assert n["retests"]["TRACE_OK"] == 1 and n["retests"]["PENDING"] == 1
    assert len(n["details"]) == 7 and private not in json.dumps(status)
    for path in ("/quan-tri", "/quan-tri/hoc-hoi-cap-nhat"):
        page = admin.get(path).get_data(as_text=True)
        assert "Học trên toàn quốc" in page and private not in page
    assert "qa:claim:0" in page and "aaaaaaaa" in page
    monkeypatch.delenv("VERCEL_GIT_COMMIT_SHA")
    assert admin.get("/admin/knowledge/learning-status").json["national"]["verified_on_version"] is None


@pytest.mark.parametrize("native, packaged, expected, count", [
    (None, "a" * 40, "a" * 40, 1),
    (None, "b" * 40, "b" * 40, 0),
    ("A" * 40, "a" * 40, "a" * 40, 1),
    ("a" * 40, "b" * 40, None, None),
    ("a" * 40, "invalid", None, None),
    ("invalid", "a" * 40, None, None),
], ids=["packaged-only", "older-retest", "matching", "conflict", "bad-package", "bad-native"])
def test_learning_retests_use_the_same_build_as_the_version_endpoint(
        hdvia, monkeypatch, native, packaged, expected, count):
    import json
    import sys
    from types import ModuleType

    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    if native is None:
        monkeypatch.delenv("VERCEL_GIT_COMMIT_SHA", raising=False)
    else:
        monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", native)
    artifact = ModuleType("_hdvia_build_identity")
    artifact.COMMIT_SHA = packaged
    monkeypatch.setitem(sys.modules, artifact.__name__, artifact)
    payload = dict(origin="national_practice", claim_id="qa:sample",
                   retest=dict(state="ONLINE_VERIFIED", sha="a" * 40, revision=1))
    connection = hdvia.db()
    try:
        connection.execute("""INSERT INTO knowledge_candidates(question,payload_json,status,created_at,updated_at)
            VALUES(?,?,?,?,?)""", ("QA", json.dumps(payload), "APPROVED", hdvia.now(), hdvia.now()))
        connection.commit()
    finally:
        connection.close()

    admin = _client(hdvia, 2)
    version = admin.get("/__version").get_json()
    status = admin.get("/admin/knowledge/learning-status?acceptance=1").get_json()
    assert version["commit"] == (expected or "")
    assert status["national"]["current_sha"] == status["acceptance"]["web_sha"] == expected
    assert status["national"]["verified_on_version"] == count
    assert status["national"]["retests"]["ONLINE_VERIFIED"] == 1


def test_live_retest_reconciliation(monkeypatch):
    from practice_verification import reconcile
    from selfqa_catalog import fingerprint
    import knowledge_claims
    monkeypatch.setattr(knowledge_claims, "has_public_evidence", lambda row: True)
    monkeypatch.setattr(knowledge_claims, "claim_source_urls", lambda row: ["https://example.invalid/1"])
    item = dict(id=8, claim_id="qa:subject", revision=2, sha="a"*40, state="ONLINE_VERIFIED")
    row = dict(knowledge_id="qa:subject", entity_id="dst:hue", topic_id="topic:09",
               question="Câu gốc", revision=2, publication_authorized=True,
               publication_status="APPROVED_FOR_PUBLICATION", origin_candidate_ids=[8])
    def check(record=item, claims=(row,), urls=("https://example.invalid/1",), sha="a"*40):
        copy = record.copy()
        result = reconcile([(copy, urls, fingerprint("Câu gốc"), ("dst:hue", "topic:09"))], claims, sha)
        assert result == {copy["audit_state"]: 1}
        return copy["audit_state"]
    assert check() == "CONFIRMED"
    assert check(claims=[dict(row, question="Khác")]) == "CHECK_QUESTION"
    assert check(claims=[dict(row, question=None)]) == "CHECK_QUESTION"
    assert check(urls=["https://example.invalid/2"]) == "CHECK_SOURCE"
    assert check(urls=["https://example.invalid/1", "https://example.invalid/2"]) == "CHECK_SOURCE"
    assert check(dict(item, revision=True)) == "NO_VERSION"
    assert check(dict(item, sha="a"*8), sha="a"*8) == "NO_VERSION"
    assert check(claims=[]) == check(claims=[row,row]) == "CHECK_CLAIM"
    assert check(claims=[dict(row, origin_candidate_ids=[9])]) == "CHECK_CLAIM"
    assert check(claims=[dict(row, publication_authorized=False)]) == "CHECK_CLAIM"
    assert check(claims=[dict(row, revision=3)]) == check(sha="b"*40) == "RETEST_CHANGED"
    assert check(sha=None) == "NO_VERSION"
    assert check(dict(item, state="ONLINE_ANSWER_ONLY")) == "CHECK_SOURCE"
    assert check(dict(item, state="PENDING", revision=None)) == "NEEDS_WEB"
    assert check(dict(item, state="RECHECK_FAILED")) == "CHECK_ANSWER"


def test_review_catalog_private_and_bounded(hdvia):
    import json
    from selfqa_catalog import catalog, fingerprint, review_page
    questions = catalog()
    assert len(questions) == len(set(questions)) == 300
    first = questions[0]
    assert first.startswith("Vị trí chính xác")
    link = (fingerprint(first), dict(status="APPROVED", audit_state="CONFIRMED"))
    assert review_page([link], {"view": "open"})["total"] == 299
    duplicated = review_page([link, link], {"view": "cases"})
    assert duplicated["confirmed"] == 0 and duplicated["rows"][0]["state"] == "AMBIGUOUS"
    connection = hdvia.db()
    private = "qa-private-" + uuid4().hex
    worked_at = "2026-12-26T13:00:00+07:00"
    try:
        for i in range(28):
            data = dict(origin="national_practice", private=private)
            connection.execute("""INSERT INTO knowledge_candidates(question,payload_json,status,created_at,updated_at)
                VALUES(?,?,?,?,?)""", (first if not i else private, json.dumps(data),
                                       "CANDIDATE", worked_at, worked_at))
        connection.commit()
    finally:
        connection.close()
    path = "/quan-tri/hoc-hoi-cap-nhat"
    assert _client(hdvia, 3).get(path + "?view=cases").status_code == 403
    admin = _client(hdvia, 2)
    def page(query):
        response = admin.get(path + query)
        assert response.status_code == 200
        body = response.get_data(as_text=True)
        assert private not in body
        return body
    # Read both ends of the paginated list. Dates remain UTC on older rows
    # outside the national summary's short list as well as on recent rows.
    assert 'datetime="2026-12-26T06:00:00Z"' in page("?view=records&page=2")
    references = page("?view=references")
    assert references.count("Cần biên nhận riêng") == 15
    assert "unesco-948" in references and "Ngày 2 đi đâu?" in references
    assert "Ninh Bình ở đâu?" in references and "Ẩm thực thì sao?" in references
    start = page("?view=cases")
    assert first in start and fingerprint(first) in start and questions[25] not in start
    assert "national_practice:" in start and "0/300" in start
    assert questions[-1] in page("?view=cases&page=999")
    assert page("?view=waiting&page=-1").count("national_practice:") == 25
    assert page("?view=waiting&page=2").count("national_practice:") == 3
    assert "Không có kết quả" in page("?view=source")
    assert "review" not in admin.get("/admin/knowledge/learning-status").json


def test_technical_execution_requires_exact_observations(monkeypatch):
    from qa import selfqa_technical as gate
    from selfqa_catalog import catalog
    rows = [dict(query=q, ok=False) for q in catalog()]
    missed = [dict(r, answer="Thiếu dữ kiện", failures=["knowledge_gap_declared"]) for r in rows]
    report = dict(target_sha="test", passed=0, failed=300, questions_evaluated=300,
                  review_version=gate.VERSION,
                  quality_checks=rows, failures=missed)
    monkeypatch.setattr(gate, "_reference_integrity_failures", lambda _: [])
    answers = [dict(question=q, answer="Thiếu dữ kiện", ok=True, intent="CULTURE",
                    data_status="UNKNOWN", evidence_count=0, subjects=[], knowledge_evidence=[], sources=[])
               for q in catalog()]
    observed = dict(target_sha="test", count=300, answers=answers)
    def measure(data):
        return gate.execution_receipt(report, data, "test")
    assert measure(observed)["executed"] == 300 and measure(observed)["errors"] == []
    assert measure(dict(observed, target_sha="stale"))["errors"]
    assert measure(dict(observed, answers=answers[:-1]))["errors"]
    answers[0]["answer"] = " "
    assert measure(observed)["executed"] == 299 and "EMPTY_OBSERVATION" in measure(observed)["errors"]
    answers[0]["answer"] = "Dữ liệu khác"
    assert "ANSWER_REPORT_MISMATCH" in measure(observed)["errors"]
    answers[0]["ok"] = False
    assert "INVALID_OBSERVATION" in measure(observed)["errors"]
    answers[0] = answers[1]
    assert "QUESTION_IDENTITY_MISMATCH" in measure(observed)["errors"]
    assert report["passed"] == 0


def test_web_index_joins_questions_without_grading_or_sending():
    from qa.selfqa_technical import web_review_index
    from selfqa_catalog import CATALOG_SHA, catalog, fingerprint
    questions = catalog()
    work = [{"question": questions[4], "action": "CHECK_MISSING_FACETS",
             "input": {"ledger": "LEDGER_UNAVAILABLE"}}]
    report = dict(target_sha="test", investigation_queue=dict(items=work),
                  failures=[{"query": questions[4]}])
    receipt = dict(executed=300, errors=[], catalog_sha=CATALOG_SHA)
    index = web_review_index(report, receipt)
    assert len(index["cases"]) == 300 and len(index["references"]) == 15
    assert index["cases"][4]["question_sha256"] == fingerprint(questions[4])
    assert index["unresolved_ledger_states"] == {"LEDGER_UNAVAILABLE": 1}
    assert index["web_acceptance"] == "PENDING" and not index["deployment_authorized"]
    with pytest.raises(ValueError):
        web_review_index(report, dict(receipt, errors=["INVALID_ANSWER_SET"]))
    work.append(work[0])
    with pytest.raises(ValueError):
        web_review_index(report, receipt)


def test_readiness_filter_shares_admin_role_and_web_hold(hdvia):
    api = "/admin/knowledge/learning-status?acceptance=1&phase=5"
    assert _client(hdvia, 3).get(api).status_code == 403
    admin = _client(hdvia, 2)
    receipt = admin.get(api).json["acceptance"]
    phase, = receipt["phases"]
    assert phase["id"] == 5 and len(phase["items"]) == 6
    assert receipt["formal_acceptance"] == "LOCKED" and receipt["web_acceptance"] == "PENDING"
    html = admin.get("/quan-tri/hoc-hoi-cap-nhat?phase=5").get_data(as_text=True)
    assert "NO-GO" in html and "Chẩn đoán nội dung cách ly" not in html
    assert "Điểm nội dung và kỹ thuật" in html and "Chống trùng" not in html
