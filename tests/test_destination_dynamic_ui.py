from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def test_destination_page_keeps_current_province_catalog_visible():
    html=(ROOT/'templates/destinations.html').read_text(encoding='utf8')
    assert 'province-grid' in html
    assert '34 TỈNH, THÀNH PHỐ' in html
    assert 'class="province-card"' in html
    assert 'id="q"' in html
    assert 'filterDest()' in html


def test_destination_search_filters_both_destinations_and_provinces():
    html=(ROOT/'templates/destinations.html').read_text(encoding='utf8')
    assert 'data-name="{{ (p.name' in html
    assert "document.querySelectorAll('.dest-tile,.province-card')" in html
    assert "x.hidden=!!q&&!name.includes(q)" in html
    assert "p.tourism_hubs" in html
