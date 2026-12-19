import pytest

import app as hdvia


@pytest.mark.parametrize("query", ["Đà Lạt", "da lat"])
def test_public_search_finds_destination_outside_highlights(query):
    client = hdvia.app.test_client()
    home = client.get("/thong-tin").get_data(as_text=True)
    assert 'href="/thong-tin/da-lat"' not in home
    results = client.get("/thong-tin", query_string={"q": query}).get_data(as_text=True)
    assert 'href="/thong-tin/da-lat"' in results
    assert 'href="/thong-tin/ha-noi"' not in results


def test_search_displays_distinct_destination_and_province_links():
    client = hdvia.app.test_client()
    response = client.get("/thong-tin?q=da+nang")
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'href="/thong-tin/da-nang"' in body
    assert 'href="/thong-tin/tinh/da-nang"' in body


def test_search_handles_empty_results_and_all_link():
    client = hdvia.app.test_client()
    assert "Không tìm thấy địa danh" in client.get("/thong-tin?q=zzzzx").get_data(as_text=True)
    assert 'href="/thong-tin/da-lat"' in client.get("/thong-tin?all=1").get_data(as_text=True)
    assert client.get("/destinations").headers["Location"] == "/kham-pha"
    assert client.get("/journey").status_code == 302
