"""Guest paths keep the existing one-chat and sign-in boundaries."""
from urllib.parse import parse_qs, urlsplit
from tests.test_conversation_issue59 import chat


def test_welcome_routes_preserve_destination(chat):
    hd, _ = chat
    client = hd.app.test_client()
    page = client.get("/").get_data(as_text=True)
    assert 'name="q"' not in page and 'id="query"' not in page
    for path, label, english in [
        ("/tro-ly-huong-dan-vien", "Trợ lý HDVIA", "HDVIA Assistant"),
        ("/hanh-trinh", "Hành trình AI", "AI Journey Planner"),
        ("/kham-pha", "Khám phá Việt Nam", "Explore Vietnam"),
        ("/kho-nghe", "Kho kinh nghiệm", "Knowledge Hub"),
    ]:
        assert f'href="{path}"' in page
        assert f'data-ui-en="{english}">{label}</' in page
        target = urlsplit(client.get(path).location)
        assert target.path == "/dang-nhap" and parse_qs(target.query)["next"] == [path]
        login = client.get(target.geturl())
        assert login.status_code == 200 and f'name="next" value="{path}"' in login.get_data(as_text=True)
    assert 'href="/gioi-thieu"' in page
    assert 'data-display-preference="language"' in page


def test_public_mission_in_both_languages(chat):
    hd, _ = chat
    response = hd.app.test_client().get("/gioi-thieu")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Người sáng lập" in page and 'data-ui-en="Founder"' in page
    assert 'href="/dang-ky"' in page and 'name="q"' not in page
    assert "miễn phí" in page and "free" in page
