from pathlib import Path
import json

BASE = Path(__file__).resolve().parents[1]


def test_representative_image_metadata_is_exposed_in_journey_context_source(monkeypatch):
    import app as hdvia
    destination = {"slug": "hue", "name": "Huế", "region": "Miền Trung",
                   "type": "Điểm đến", "overview": "Dữ kiện mẫu"}
    monkeypatch.setattr(hdvia, "BY_NAME", {"huế": destination})
    monkeypatch.setattr(hdvia, "DESTINATIONS", [destination])
    monkeypatch.setattr(hdvia, "_trusted_representative_media", lambda d: {
        "image_url": "https://example.invalid/fixture.png",
        "source_url": "https://example.invalid/source",
        "license": "CC BY 4.0", "artist": "Fixture",
    })
    from unittest.mock import Mock
    reader = Mock(return_value=[])
    monkeypatch.setattr(hdvia, "load_reference_warehouse", reader)
    rows = hdvia._destination_context_for_places(["Huế", "Điểm mẫu khác"], allow_live_research=False)
    row = next(r for r in rows if r["name"] == "Huế")
    assert row["image_query"] == "Huế Vietnam"
    assert row["image_url"] == "https://example.invalid/fixture.png"
    # The reference reader is called by the real context builder; no network.
    reader.assert_called_once_with()


def test_journey_template_has_lightweight_representative_image_hook():
    from html.parser import HTMLParser
    from flask import render_template
    from qa.workspace_layout_fixture import app
    from journey_workspace_view import workspace_view

    class Page(HTMLParser):
        def __init__(self):
            super().__init__()
            self.cards = []
            self.scripts = []
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if "data-place-image" in attrs:
                self.cards.append(attrs)
            if tag == "script" and "src" in attrs:
                self.scripts.append(attrs["src"])

    result = {"answer": "Dữ liệu mẫu", "destination_context": [
        {"name": "Huế", "lat": 16, "lon": 108, "overview": "Thông tin mẫu",
         "image_url": "https://example.invalid/fixture.png",
         "image_source_url": "https://example.invalid/source",
         "image_artist": "Fixture", "image_license": "CC BY 4.0"}
    ]}
    with app.test_request_context("/journey"):
        html = render_template("journey.html", user={"name": "QA", "role": "GUIDE"},
                               version="fixture", csrf_token="fixture", result=result,
                               journey_error=None, workspace_data=workspace_view(result, 42))
    page = Page()
    page.feed(html)
    card, = [r for r in page.cards if r["data-place-image"] == "Huế"]
    assert card["data-image-url"] == "https://example.invalid/fixture.png"
    assert card["data-image-source"] == "https://example.invalid/source"
    assert card["data-image-license"] == "CC BY 4.0"
    assert card["data-image-artist"] == "Fixture"
    assert card["data-lat"] == "16" and card["data-lon"] == "108"
    assert any("/static/hdvia-journey-chat.js" in src for src in page.scripts)
    # Actual decode, fallback and attribution are also asserted by the
    # required workspace-layout-check.cjs browser suite, not inline strings.


def test_kpd_reference_records_remain_compact_and_attributed():
    data = json.loads((BASE / "data/warehouse/khamphadisan_seed_2026.json").read_text(encoding="utf-8"))
    assert data["policy"] == "compact_structured_reference_only"
    assert all(r.get("source") for r in data["records"])
    assert all(r.get("status") in {"REFERENCE", "DISCOVERY_SOURCE", "SOURCE_INDEX"} for r in data["records"])
