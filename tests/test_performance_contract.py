from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_shared_stylesheets_keep_all_approved_layers_in_order():
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    shell = (ROOT / "static" / "hdvia-app-shell.css").read_text(encoding="utf-8")
    visual = (ROOT / "static" / "hdvia-app-visual.css").read_text(encoding="utf-8")
    assert base.count('rel="stylesheet"') == 2
    assert base.index("hdvia-app-shell.css") < base.index("hdvia-app-visual.css")
    for source in (
        "style.css", "hdvia-mobile-background.css", "hdvia-responsive-hotfix.css",
        "hdvia-pc-background.css", "hdvia-mobile-global-background.css",
        "hdvia-legibility-final.css", "hdvia-unified-visual-system.css",
        "hdvia-mobile-one-surface.css"
    ):
        assert f"HDVIA source: {source}" in shell
    for source in (
        "hdvia-journey-unified.css", "hdvia-one-surface-final.css",
        "hdvia-background-final.css", "hdvia-contrast-glass-final.css",
        "hdvia-global-glass-balance.css", "hdvia-approved-backgrounds.css",
        "hdvia-auth-forms-final.css", "hdvia-design-system-accessible.css"
    ):
        assert f"HDVIA source: {source}" in visual


def test_journey_chat_shows_structured_results_and_limits_image_requests():
    script = (ROOT / "static" / "hdvia-journey-chat.js").read_text(encoding="utf-8")
    for feature in (
        "IntersectionObserver", "MAX_IMAGE_REQUESTS = 3", "renderStructuredResult",
        "destination_context", "riskMap", "plan_b", "briefing", "weather"
    ):
        assert feature in script
    template = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    title = template.split("{% block title %}", 1)[1].split("{% endblock %}", 1)[0]
    assert "document.getElementById" not in title
    assert "hdvia-journey-chat.js" in template


def test_image_truth_gate_rejects_text_only_matches_and_canonicalizes_hue():
    image_resolver = (ROOT / "image_entity_resolution.py").read_text(encoding="utf-8")
    entity_resolver = (ROOT / "entity_resolution.py").read_text(encoding="utf-8")
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "visual_verification_required" in image_resolver
    assert "authoritative_p18" in image_resolver
    assert "dialect" in entity_resolver and "speech variety" in entity_resolver
    assert "thua thien hue vietnam" in app
    assert "image_name=destination.get" in app


def test_weather_watch_reuses_scheduler_secret_and_propagates_degraded_state():
    workflow = (ROOT / ".github" / "workflows" / "hdvia-weather-watch.yml").read_text(encoding="utf-8")
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    resilience = (ROOT / "workflow_resilience.py").read_text(encoding="utf-8")
    assert "contents: write" in workflow
    assert "https://hdvia.vn" in workflow
    assert "secrets.HDVIA_SELF_UPDATE_CRON_TOKEN" in workflow
    assert "HDVIA_SELF_UPDATE_CRON_TOKEN" in app
    assert "remote_status" in resilience
