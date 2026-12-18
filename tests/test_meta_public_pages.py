from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]

def test_meta_public_policy_pages_contract():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    ast.parse(src)
    for route in ("/dieu-khoan", "/chinh-sach", "/xoa-du-lieu"):
        assert route in src
    assert (ROOT / "templates" / "privacy.html").exists()
    assert (ROOT / "templates" / "terms.html").exists()
    assert (ROOT / "templates" / "data_deletion.html").exists()

def test_data_deletion_page_has_contact_and_instructions(monkeypatch):
    from app import app

    client = app.test_client()
    for configured, expected in (("privacy@example.invalid", "privacy@example.invalid"), (" ", "admin@hdvia.vn")):
        monkeypatch.setenv("HDVIA_ADMIN_EMAIL", configured)
        for path in ("/xoa-du-lieu", "/data-deletion", "/data_deletion"):
            response = client.get(path)
            assert response.status_code == 200
            page = response.get_data(as_text=True)
            assert f'mailto:{expected}' in page
            assert "Yêu cầu xóa dữ liệu HDVIA" in page
            assert all(provider in page for provider in ("Facebook", "Google", "Zalo"))
