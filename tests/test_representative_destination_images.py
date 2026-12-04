from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_curated_representative_image_registry_is_complete():
    from media_defaults import REPRESENTATIVE_MEDIA, media_for_slug
    expected = {"ha-noi", "ha-long", "hue", "da-nang", "hoi-an", "my-son", "nha-trang", "da-lat"}
    assert expected.issubset(REPRESENTATIVE_MEDIA)
    for slug in expected:
        media = media_for_slug(slug)
        assert media["image_url"].startswith("https://commons.wikimedia.org/wiki/Special:Redirect/file/")
        assert media["source_url"].startswith("https://commons.wikimedia.org/wiki/File:")
        assert media["license"]
        assert media["artist"]


def test_destination_compatibility_route_does_not_bypass_journey_image_gate():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert '@app.get("/destinations/<slug>")' in app
    assert 'return redirect(url_for("journey", q=f"Thông tin điểm đến {d[\'name\']}"))' in app
    assert "def _trusted_representative_media(destination):" in app
    gate = app[app.index("def _trusted_representative_media(destination):"):app.index("def _destination_context_for_places(places):")]
    assert "license_reuse_allowed(media.get(\"license\"))" in gate
    assert 'verified.get("ok") is True' in gate
    assert 'visual.get("status") == "VERIFIED"' in gate


def test_journey_template_uses_live_fail_closed_image_flow_and_neutral_fallback():
    html = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert "data-place-image" in html
    assert "data-image-url=" in html
    assert "const applyImage=(data)=>" in html
    assert "if(!applyImage({image_url:node.dataset.imageUrl" in html
    assert "const fetchLive=async()=>" in html
    assert "node.dataset.liveFallbackTried" in html
    assert "'/static/destinations/'+slug+'.svg'" in html
