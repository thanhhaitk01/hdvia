from pathlib import Path


def test_strategic_roadmap_source_exists_and_is_internal():
    root = Path(__file__).resolve().parents[1]
    roadmap = root / "data" / "system" / "strategic_roadmap.md"
    text = roadmap.read_text(encoding="utf-8")
    assert "KHO NỘI BỘ" in text
    assert "Continuous Tourism Intelligence" in text
    assert "Tourism Radar" in text
    assert "Autonomous Tourism Evolution" in text
    assert "100.000 CÂU HỎI" in text


def test_admin_route_and_navigation_are_protected():
    root = Path(__file__).resolve().parents[1]
    app = (root / "app.py").read_text(encoding="utf-8")
    dashboard = (root / "templates" / "admin_dashboard.html").read_text(encoding="utf-8")
    base = (root / "templates" / "base.html").read_text(encoding="utf-8")
    assert '@app.get("/admin/dinh-huong-dai-han")' in app
    assert '@role_required("ADMIN","SUPER_ADMIN")' in app
    assert "strategic_roadmap" in app
    assert "/admin/dinh-huong-dai-han" in dashboard
    assert "/admin/dinh-huong-dai-han" in base
    assert "KHO NỘI BỘ" in (root / "templates" / "admin_strategic_roadmap.html").read_text(encoding="utf-8")
