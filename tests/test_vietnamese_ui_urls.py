"""Canonical Vietnamese UI routes keep the legacy application contracts."""
from contextlib import closing
from io import BytesIO
import re
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import pytest
from flask import session, url_for
from werkzeug.security import generate_password_hash


WORKSPACES = {
    "ask": "/hoi-hdvia",
    "discover": "/kham-pha",
    "narration": "/thuyet-minh",
}

ADMIN_PAGES = {
    "": "",
    "/users": "/thanh-vien",
    "/guides": "/huong-dan-vien",
    "/doi-tac": "/doi-tac",
    "/xac-minh": "/xac-minh",
    "/phan-quyen": "/phan-quyen",
    "/kho-du-lieu": "/kho-du-lieu",
    "/kho-du-lieu-8": "/kho-du-lieu-8",
    "/hoc-hoi-cap-nhat": "/hoc-hoi-cap-nhat",
    "/connect": "/ket-noi",
    "/api-keys": "/khoa-api",
    "/kinh-nghiem": "/kiem-duyet-kho-nghe",
    "/audit": "/nhat-ky",
    "/bao-loi": "/bao-loi",
}

FORM_ROUTES = [
    ("/register", "/dang-ky"),
    ("/login", "/dang-nhap"),
    ("/guide/apply", "/tai-khoan/xac-minh-huong-dan-vien"),
    ("/partner/apply", "/tai-khoan/xac-minh-doi-tac"),
    ("/account/connections/google/disconnect", "/tai-khoan/lien-ket/google/ngat-ket-noi"),
    ("/account/delete", "/tai-khoan/xoa-tai-khoan"),
    ("/thong-bao/81/read", "/thong-bao/81/da-doc"),
    ("/kinh-nghiem/viet", "/kho-nghe/viet-bai"),
    ("/kinh-nghiem/thuyet-minh/qa-draft", "/kho-nghe/thuyet-minh/qa-draft"),
    ("/admin/api-keys", "/quan-tri/khoa-api"),
    ("/admin/users/19/identity", "/quan-tri/thanh-vien/19/dinh-danh"),
    ("/admin/users/19/update", "/quan-tri/thanh-vien/19/cap-nhat"),
    ("/admin/users/19/delete", "/quan-tri/thanh-vien/19/xoa"),
    ("/admin/guides/14", "/quan-tri/huong-dan-vien/14"),
    ("/admin/doi-tac/13", "/quan-tri/doi-tac/13"),
    ("/admin/kinh-nghiem/16/policy", "/quan-tri/kiem-duyet-kho-nghe/16/chinh-sach"),
    ("/admin/kinh-nghiem/16/publish", "/quan-tri/kiem-duyet-kho-nghe/16/xuat-ban"),
    ("/admin/kinh-nghiem/16/reject", "/quan-tri/kiem-duyet-kho-nghe/16/tu-choi"),
    ("/admin/kho-du-lieu/add", "/quan-tri/kho-du-lieu/them"),
    ("/admin/bao-loi", "/quan-tri/bao-loi"),
    ("/championship/admin/questions/import", "/quan-tri/kiem-duyet-kho-nghe/cau-hoi/nhap"),
    ("/championship/admin/questions/candidates/qa-id/edit", "/quan-tri/kiem-duyet-kho-nghe/cau-hoi/ung-vien/qa-id/sua"),
    ("/championship/admin/questions/candidates/qa-id/qa", "/quan-tri/kiem-duyet-kho-nghe/cau-hoi/ung-vien/qa-id/kiem-tra"),
    ("/championship/admin/questions/candidates/qa-id/review", "/quan-tri/kiem-duyet-kho-nghe/cau-hoi/ung-vien/qa-id/duyet"),
]


@pytest.fixture
def application(tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "DB", str(tmp_path / "url-fixture.sqlite3"))
    monkeypatch.setenv("HDVIA_PRIVATE_REPORTS_ENABLED", "1")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    app.init_db()
    return app


def add_identity(application, role, account_type):
    email = account_type.lower() + "@example.invalid"
    with closing(application.db()) as conn:
        uid = conn.execute(
            "INSERT INTO users(name,email,password_hash,role,trust_level,status,created_at) VALUES(?,?,?,?,?,?,?)",
            ("Hồ sơ QA", email, generate_password_hash("qa-fixture-password"),
             role, "L2", "ACTIVE", application.now()),
        ).lastrowid
        conn.execute(
            "INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(?,?,?)",
            (uid, account_type, "VERIFIED"),
        )
        conn.commit()
    return uid, email


def signed_in(application, uid):
    client = application.app.test_client()
    with client.session_transaction() as session:
        session.update(uid=uid, session_version=1)
    return client


def csrf_for(application, uid):
    with application.app.test_request_context():
        session.update(uid=uid, session_version=1)
        return application.csrf_token()


def test_post_aliases_bind_to_the_same_handlers_and_keep_ids(application):
    flask_app = application.app
    adapter = flask_app.url_map.bind("example.invalid")
    for old, new in FORM_ROUTES:
        old_endpoint, old_args = adapter.match(old, method="POST")
        new_endpoint, new_args = adapter.match(new, method="POST")
        assert flask_app.view_functions[old_endpoint] is flask_app.view_functions[new_endpoint], (old, new)
        assert old_args == new_args
        with flask_app.test_request_context():
            assert url_for(new_endpoint, **new_args) == new
    for method in ("GET", "POST"):
        for path in ("/journey", "/hanh-trinh", "/tro-ly-huong-dan-vien", *WORKSPACES.values()):
            assert adapter.match(path, method=method)[0] == "journey"
    assert adapter.match("/auth/google/callback") == ("oauth_callback", {"provider": "google"})
    assert adapter.match("/api/internal/automation/tick")[0] == "vercel_automation_tick"
    assert adapter.match("/championship/api/answer", method="POST")[0] == "championship.save_answer"


def test_new_assistant_preserves_query_mode_and_access(application):
    path = "/tro-ly-huong-dan-vien"
    query = [("mode", "narration"), ("saved", "53"), ("q", "Đà Nẵng"), ("tag", "a"), ("tag", "b")]
    guest = application.app.test_client()
    gate = guest.get(path, query_string=query)
    target = urlsplit(parse_qs(urlsplit(gate.location).query)["next"][0])
    assert target.path == path and parse_qs(target.query) == {
        "mode": ["narration"], "saved": ["53"], "q": ["Đà Nẵng"], "tag": ["a", "b"],
    }
    assert 'href="/tro-ly-huong-dan-vien?mode=narration&amp;saved=53' in guest.get("/tac-nghiep", query_string=query).text

    user, _ = add_identity(application, "USER", "TRAVELER")
    partner, _ = add_identity(application, "PARTNER", "TOUR_OPERATOR")
    member = signed_in(application, user)
    member_page = member.get(path + "?mode=narration")
    assert member_page.status_code == 200
    assert 'action="/tro-ly-huong-dan-vien"' in member_page.text
    assert 'id="hdvia-narration-controls" open' in member_page.text
    assert member_page.headers["Permissions-Policy"].endswith("microphone=(self)")
    for legacy in ("/tac-nghiep", "/kham-pha", "/hanh-trinh", "/hoi-hdvia", "/thuyet-minh", "/tro-ly-ai"):
        response = member.get(legacy)
        assert response.status_code == 200 and response.text.count('id="journey-chat-form"') == 1
    assert member.post(path, data={"query": "Thiếu CSRF"}).status_code == 400
    assert signed_in(application, partner).get(path).status_code == 403


def test_uploaded_guide_card_is_private_and_survives_a_fresh_worker(application, monkeypatch, tmp_path):
    from PIL import Image

    guide, email = add_identity(application, "USER", "TRAVELER")
    admin, _ = add_identity(application, "SUPER_ADMIN", "SUPER_ADMIN")
    member = signed_in(application, guide)
    path = "/tai-khoan/xac-minh-huong-dan-vien"
    fields = {"csrf_token": csrf_for(application, guide), "card_number": "QA-001", "card_type": "Nội địa"}
    rejected = member.post(path, data={**fields, "card_image": (BytesIO(b"QA file"), "card.png")})
    assert rejected.location == path
    image = BytesIO()
    Image.new("RGB", (80, 32), "navy").save(image, "PNG")
    image.seek(0)
    posted = member.post(path, data={**fields, "card_image": (image, "card.png")})
    assert posted.status_code == 302 and posted.location == "/tai-khoan"
    with closing(application.db()) as conn:
        record = conn.execute("SELECT id,status FROM guide_applications WHERE user_id=?", (guide,)).fetchone()
        assert record["status"] == "PENDING_REVIEW"

    # The reviewer is handled by a different instance with no local upload files.
    monkeypatch.setattr(application, "UPLOAD", str(tmp_path / "empty-worker"))
    asset = f'/quan-tri/huong-dan-vien/{record["id"]}/anh'
    assert member.get(asset).status_code == 403
    reviewer = signed_in(application, admin)
    card = reviewer.get(asset)
    assert card.status_code == 200 and card.mimetype == "image/jpeg"
    assert card.headers["Cache-Control"] == "private, no-store"
    assert card.headers["X-Content-Type-Options"] == "nosniff"
    with Image.open(BytesIO(card.data)) as read_back:
        assert read_back.size == (80, 32) and not read_back.getexif()
    review = reviewer.post(asset.removesuffix("/anh"), data={"csrf_token": csrf_for(application, admin), "action": "APPROVE"})
    assert review.status_code == 302
    assert member.get("/tai-khoan").status_code == 302
    member.get("/dang-nhap")
    with member.session_transaction() as browser:
        token = browser["csrf_token"]
    assert member.post("/dang-nhap", data={"email": email, "password": "qa-fixture-password", "csrf_token": token}).status_code == 302
    assert "Đã xác minh" in member.get("/tai-khoan").text


@pytest.mark.parametrize(("role", "account_type"), [
    ("USER", "USER"), ("GUIDE", "GUIDE"), ("PARTNER", "TOUR_OPERATOR"),
    ("PARTNER", "TRANSPORT"), ("PARTNER", "HOTEL"), ("PARTNER", "RESTAURANT"),
    ("PARTNER", "SHOPPING"), ("ADMIN", "ADMIN"), ("SUPER_ADMIN", "SUPER_ADMIN"),
])
def test_role_permissions_agree_between_url_sets(application, role, account_type):
    uid, _ = add_identity(application, role, account_type)
    client = signed_in(application, uid)
    pairs = {
        ("/profile", "/tai-khoan"): 200,
        ("/account/connections", "/tai-khoan/lien-ket"): 200,
        ("/journey", "/hanh-trinh"): 403 if role == "PARTNER" else 200,
        ("/kinh-nghiem", "/kho-nghe"): 403 if role == "PARTNER" else 200,
        ("/kinh-nghiem/viet", "/kho-nghe/viet-bai"): 200 if role in {"GUIDE", "ADMIN", "SUPER_ADMIN"} else 403,
    }
    for previous, current in ADMIN_PAGES.items():
        allowed = role in {"ADMIN", "SUPER_ADMIN"}
        if previous in {"/api-keys", "/bao-loi"}:
            allowed = role == "SUPER_ADMIN"
        pairs[("/admin" + previous, "/quan-tri" + current)] = 200 if allowed else 403
    for pair, expected in pairs.items():
        for path in pair:
            response = client.get(path)
            assert response.status_code == expected, (role, path, response.status_code)
            assert response.headers["X-Robots-Tag"] == "noindex"


@pytest.mark.parametrize("login_path", ["/login", "/dang-nhap"])
def test_login_post_preserves_legacy_query_and_session(application, login_path):
    uid, email = add_identity(application, "USER", "USER")
    client = application.app.test_client()
    query = [("view", "narration"), ("q", "Địa danh có dấu"), ("saved", "55"), ("tag", "1"), ("tag", "2")]
    response = client.get("/journey", query_string=query)
    login_url = urlsplit(response.location)
    assert login_url.path == "/dang-nhap"
    next_url = parse_qs(login_url.query)["next"][0]
    assert urlsplit(next_url).path == "/thuyet-minh"
    assert parse_qs(urlsplit(next_url).query) == {"q": ["Địa danh có dấu"], "saved": ["55"], "tag": ["1", "2"]}

    client.get(login_path, query_string={"next": next_url})
    with client.session_transaction() as session:
        token = session["csrf_token"]
    response = client.post(login_path, data={"email": email, "password": "qa-fixture-password",
                                             "csrf_token": token, "next": next_url})
    assert response.location == next_url
    with client.session_transaction() as session:
        assert session["uid"] == uid
        journey_session = session["journey_session_id"]
    for view, path in WORKSPACES.items():
        for route in (path, "/journey?view=" + view):
            page = client.get(route)
            assert page.status_code == 200 and f'action="{path}"' in page.text
            assert "microphone=(self)" in page.headers["Permissions-Policy"]
            assert "wasm-unsafe-eval" in page.headers["Content-Security-Policy"]
    with client.session_transaction() as session:
        assert session["journey_session_id"] == journey_session
    for route in ("/dang-nhap", "/register", "/dang-xuat/?ignored=1", "/logout"):
        with application.app.test_request_context():
            assert application.safe_next(route) == "/tai-khoan"


def test_knowledge_post_csrf_body_and_moderation_on_both_routes(application):
    guide, _ = add_identity(application, "GUIDE", "GUIDE")
    admin, _ = add_identity(application, "ADMIN", "ADMIN")
    client = signed_in(application, guide)
    moderator = signed_in(application, admin)
    for create, action in [
        ("/kinh-nghiem/viet", "/admin/kinh-nghiem/{id}/publish"),
        ("/kho-nghe/viet-bai", "/quan-tri/kiem-duyet-kho-nghe/{id}/xuat-ban"),
    ]:
        title = "Tiêu đề giả lập " + create
        body = "Nội dung thử nghiệm có dấu dài quá hai mươi ký tự."
        form = {"title": title, "place": "Địa điểm giả lập", "content": body}
        assert client.post(create, data=form).status_code == 400
        token = csrf_for(application, guide)
        result = client.post(create, data={**form, "csrf_token": token})
        assert result.status_code == 302 and result.location == "/kho-nghe"
        with closing(application.db()) as conn:
            record = conn.execute("SELECT id,content,status FROM knowledge_posts WHERE title=?", (title,)).fetchone()
        assert (record["content"], record["status"]) == (body, "PENDING_REVIEW")
        review = action.format(id=record["id"])
        assert client.post(review, data={"csrf_token": token}).status_code == 403
        assert moderator.post(review).status_code == 400
        admin_token = csrf_for(application, admin)
        accepted = moderator.post(review, data={"csrf_token": admin_token})
        assert accepted.status_code == 302 and accepted.location == "/quan-tri/kiem-duyet-kho-nghe"
        assert client.get(f"/kho-nghe/{record['id']}").status_code == 200


def test_guide_review_submits_csrf_from_the_rendered_form(application):
    applicant, email = add_identity(application, "USER", "TRAVELER")
    admin, _ = add_identity(application, "ADMIN", "ADMIN")
    with closing(application.db()) as conn:
        application_id = conn.execute(
            "INSERT INTO guide_applications(user_id,card_number,card_type,card_image,created_at) "
            "VALUES(?,?,?,?,?)",
            (applicant, "QA-001", "Giả lập", "qa-guide.png", application.now()),
        ).lastrowid
        conn.execute(
            "UPDATE user_identity_profiles SET account_type='GUIDE', verification_status='PENDING' WHERE user_id=?",
            (applicant,),
        )
        conn.commit()

    reviewer = signed_in(application, admin)
    candidate = signed_in(application, applicant)
    path = f"/quan-tri/huong-dan-vien/{application_id}"
    action = {"action": "APPROVE", "note": "Duyệt hồ sơ giả lập"}
    assert candidate.post(path, data=action).status_code == 403
    assert reviewer.post(path, data=action).status_code == 400
    assert candidate.get("/kho-nghe/viet-bai").status_code == 403

    form = reviewer.get(path)
    assert form.status_code == 200
    token = re.search(r'<input type="hidden" name="csrf_token" value="([^"]+)">', form.text)
    assert token
    approved = reviewer.post(path, data={**action, "csrf_token": token[1]})
    assert approved.status_code == 302 and approved.location == path
    assert candidate.get("/kho-nghe/viet-bai").status_code == 302
    candidate.get("/dang-nhap")
    with candidate.session_transaction() as browser:
        login_token = browser["csrf_token"]
    assert candidate.post("/dang-nhap", data={"email": email, "password": "qa-fixture-password", "csrf_token": login_token}).status_code == 302
    assert candidate.get("/kho-nghe/viet-bai").status_code == 200


def test_discovery_slugs_seo_and_private_indexing(application):
    client = application.app.test_client()
    target = urlsplit(client.get("/destinations/hoi-an?tag=1&tag=2").location)
    assert target.path == "/kham-pha"
    assert parse_qs(target.query) == {"diem": ["hoi-an"], "q": ["Thông tin điểm đến Hội An"], "tag": ["1", "2"]}
    assert client.get("/destinations/qa-no-such-location").status_code == 404
    assert client.get("/knowledge?q=ABC").location == "/kho-nghe?q=ABC"
    paths = {urlsplit(node.text).path for node in ElementTree.fromstring(client.get("/sitemap.xml").data).findall(".//{*}loc")}
    public = {"/", "/thong-tin", "/thong-tin/tinh", "/dieu-khoan", "/chinh-sach-rieng-tu",
              "/chinh-sach-du-lieu", "/xoa-du-lieu", "/quy-chuan"}
    assert public <= paths
    assert all(path in public or path.startswith("/thong-tin/") for path in paths)
    for path in public | {"/chinh-sach", "/data-deletion"}:
        response = client.get(path)
        expected = {"/chinh-sach": "/chinh-sach-rieng-tu", "/data-deletion": "/xoa-du-lieu"}.get(path, path)
        assert response.status_code == 200
        assert f'rel="canonical" href="http://localhost{expected}"' in response.text or             f'rel="canonical" href="https://hdvia.vn{expected}"' in response.text
        assert "X-Robots-Tag" not in response.headers
    assert client.get("/dang-nhap").headers["X-Robots-Tag"] == "noindex"
    assert client.get("/quan-tri").status_code == 403


def test_offline_reader_is_public_shell_and_owner_is_private(application):
    client = application.app.test_client()
    shell = client.get("/doc-ngoai-tuyen")
    assert shell.status_code == 200
    assert "Dữ liệu động chưa cập nhật" in shell.text
    assert 'name="csrf_token"' not in shell.text
    assert "/api/v1/conversation" not in shell.text
    assert client.get("/hdvia-offline-worker.js").headers["Cache-Control"] == "no-cache"
    assert client.get("/api/v1/offline/owner").status_code == 401

    member, _ = add_identity(application, "USER", "TRAVELER")
    admin, _ = add_identity(application, "ADMIN", "ADMIN")
    traveler = signed_in(application, member)
    first = traveler.get("/api/v1/offline/owner")
    assert first.status_code == 200 and "no-store" in first.headers["Cache-Control"]
    assert set(first.json) == {"owner"}
    assert first.json["owner"] != signed_in(application, admin).get("/api/v1/offline/owner").json["owner"]
    assert traveler.get("/doc-ngoai-tuyen").data == shell.data
    traveler.get("/dang-xuat")
    assert traveler.get("/api/v1/offline/owner").status_code == 401
