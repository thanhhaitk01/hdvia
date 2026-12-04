from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf-8")
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
JOURNEY = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
PC_BG = (ROOT / "static" / "hdvia-pc-background.css").read_text(encoding="utf-8")
MOBILE_BG = (ROOT / "static" / "hdvia-mobile-global-background.css").read_text(encoding="utf-8")


def test_legacy_assistant_entry_routes_to_the_single_journey_conversation():
    start = APP.index('@app.route("/tro-ly-ai", methods=["GET", "POST"])')
    end = APP.index("\n\ndef _normalize_journey_input", start)
    route = APP[start:end]
    assert 'return redirect(url_for("journey"))' in route
    assert 'return redirect(url_for("journey", q=question), code=303)' in route
    assert 'require_csrf()' in route
    assert 'render_template("ai_assistant.html"' not in route


def test_all_conversation_queries_use_the_unified_journey_router():
    assert 'if request.method=="GET" and query:' in APP
    assert 'result, error = _ai_query_analyze(query)' in APP
    assert 'conversation_engine.answer(q, journey=journey_context)' in APP
    assert 'Một nơi để lập lịch trình' in JOURNEY
    assert 'name="query"' in JOURNEY


def test_destination_discovery_legacy_route_keeps_compatibility():
    start = APP.index('@app.get("/destinations")')
    end = APP.index('@app.get("/destinations/<slug>")', start)
    assert 'redirect(url_for("journey"))' in APP[start:end]


def test_approved_pc_and_mobile_background_assets_remain_referenced():
    assert 'hdvia-fixed-background.jpg' in PC_BG
    assert 'hdvia-mobile-background.jpg' in MOBILE_BG
    assert (ROOT / "static" / "backgrounds" / "hdvia-fixed-background.jpg").exists()
    assert (ROOT / "static" / "backgrounds" / "hdvia-mobile-background.jpg").exists()


def test_header_keeps_existing_hdvia_brand_asset():
    assert "assets/hdvia-logo.png" in BASE
    assert (ROOT / "static" / "assets" / "hdvia-logo.png").exists()
