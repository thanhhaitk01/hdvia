from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_destinations_template_renders_representative_image_url():
    html=(ROOT / "templates" / "destinations.html").read_text(encoding="utf-8")
    assert "destination-representative-image" in html
    assert "d.get('image_url')" in html
    assert "d.get('image_status') == 'PIXEL_VERIFIED'" in html
    assert 'alt="Ảnh đại diện {{d.name}}"' in html

def test_destination_detail_template_renders_representative_image_url():
    html=(ROOT / "templates" / "destination_detail.html").read_text(encoding="utf-8")
    assert "destination-detail-image" in html
    assert "destination.get('image_url')" in html
    assert "destination.get('image_status') == 'PIXEL_VERIFIED'" in html
    assert 'alt="Ảnh đại diện {{destination.name}}"' in html

def test_rendering_is_backed_by_destination_context_metadata():
    app=(ROOT / "app.py").read_text(encoding="utf-8")
    assert '"image_url":media.get("image_url")' in app
    assert '"image_source_url":media.get("source_url")' in app


def test_journey_image_pipeline_has_single_truth_gate():
    app=(ROOT / "app.py").read_text(encoding="utf-8")
    assert "def _trusted_representative_media(destination):" in app
    assert "resolver.verify_known_image(" in app
    assert '"image_status":media.get("status")' in app
    assert '"image_verification":media.get("visual_verification")' in app


def test_curated_image_gate_requires_persisted_pixel_and_rights_evidence():
    app=(ROOT / "app.py").read_text(encoding="utf-8")
    assert 'media.get("status") != "PIXEL_VERIFIED"' in app
    assert 'media.get("image_status") != "PIXEL_VERIFIED"' in app
    assert 'media.get("verified") is not True' in app
    assert 'stored_visual.get("status") == "VERIFIED"' in app
    assert '"INGESTION_PIXEL_EVIDENCE"' in app


def test_journey_client_rejects_non_pixel_verified_images_and_no_slug_fallback():
    html=(ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert "data-image-status" in html
    assert "ns.place_info.get('image_status') == 'PIXEL_VERIFIED'" in html
    assert "journey-image-pending" in html
    assert "const imageStatus = data.image_status || node.dataset.imageStatus || ''" in html
    assert "if(imageStatus !== 'PIXEL_VERIFIED') return false" in html
    assert "image_status:node.dataset.imageStatus" in html
    assert "slug ? '/static/destinations/'" not in html


def test_official_image_discovery_cannot_bypass_pixel_truth_gate():
    media=(ROOT / "media_acquisition.py").read_text(encoding="utf-8")
    assert "pixel = image_resolver.verify_known_image(" in media
    assert 'if pixel.get("ok"):' in media
    assert '"image_status": "PIXEL_VERIFIED"' in media


def test_public_destination_routes_use_the_same_pixel_truth_gate():
    app=(ROOT / "app.py").read_text(encoding="utf-8")
    assert "def _destination_with_verified_media(destination):" in app
    assert 'item["image_url"]=media.get("image_url") if media.get("status") == "PIXEL_VERIFIED" else None' in app
    assert 'destinations=_destinations_with_verified_media(DESTINATIONS)' in app
    assert 'destination=_destination_with_verified_media(d)' in app
    assert 'data=_destinations_with_verified_media([' in app
    assert 'return jsonify(_destination_with_verified_media(d))' in app


def test_destination_surfaces_do_not_use_generic_or_legacy_photo_backgrounds():
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
    marker = "/* IMAGE TRUTH: destination surfaces must never fall back to generic or legacy photos."
    assert marker in css
    safe_rules = css.split(marker, 1)[1]
    assert ".dest-hero,.knowledge-hero" in safe_rules
    assert ".dest-photo" in safe_rules
    assert ".hdvia-path-destination .hdvia-path-image" in safe_rules
    assert ".hdvia-da-nang-scene" in safe_rules
    assert "background-image:none!important" in safe_rules
    assert "images.unsplash.com" not in safe_rules
    assert "thumb.wikimedia.org" not in safe_rules


def test_legacy_destination_illustrations_are_removed_from_active_catalogue():
    import json

    data = json.loads((ROOT / "data" / "destination_media.json").read_text(encoding="utf-8"))
    assert data["destinations"] == {}
    assert "vô hiệu hóa" in data["purpose"].lower()
    for name in ("da-nang.svg", "hoi-an.svg", "hue.svg"):
        assert not (ROOT / "static" / "destinations" / name).exists()


def test_unverified_scenic_backgrounds_are_removed_and_not_referenced():
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
    for name in (
        "hdvia-fixed-background.jpg", "hdvia-mobile-background.jpg",
        "hdvia-danang-reference.svg", "hdvia-home-reference.svg",
        "home-danang-reference.svg", "home-hero-reference.svg",
        "home-card-destination.svg", "hdvia-card-destination.svg",
    ):
        assert not (ROOT / "static" / "backgrounds" / name).exists()
        assert name not in css
    marker = "/* IMAGE TRUTH: unverified composite and generic landscape backgrounds are disabled."
    assert marker in css
    safe = css.split(marker, 1)[1]
    assert "background-image:none!important" in safe
    assert "linear-gradient(135deg,#06345b,#087fa8)" in safe


def test_stylesheets_do_not_keep_unverified_external_photo_fallbacks():
    css_paths = (
        "style.css", "hdvia-pc-background.css", "hdvia-background-final.css",
        "hdvia-mobile-global-background.css", "hdvia-mobile-background.css",
    )
    for name in css_paths:
        content = (ROOT / "static" / name).read_text(encoding="utf-8")
        assert "images.unsplash.com" not in content
        assert "thumb.wikimedia.org" not in content



def test_destination_surfaces_render_visible_image_source_and_license_attribution():
    destinations=(ROOT / "templates" / "destinations.html").read_text(encoding="utf-8")
    detail=(ROOT / "templates" / "destination_detail.html").read_text(encoding="utf-8")
    journey=(ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert "image-attribution" in destinations and "image_license" in destinations
    assert "image-attribution" in detail and "image_source_url" in detail
    assert "journey-image-source-link" in journey
    assert "data-image-source-url" in journey
    assert "sourceUrl=data.source_url || node.dataset.imageSourceUrl" in journey
