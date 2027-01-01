"""31 December home layout and real request routing, including language pairs."""
from pathlib import Path
import re

import pytest
from tests.test_conversation_issue59 import chat


@pytest.mark.parametrize("deployment", ["production", "preview"])
def test_trial_is_only_in_menu_and_mode_links_do_not_skip_login(chat, monkeypatch, deployment):
    hd, _ = chat
    monkeypatch.setenv("VERCEL_ENV", deployment)
    monkeypatch.setattr(hd, "database_url", lambda: "configured")
    client = hd.app.test_client()
    html = client.get("/").text
    header, main = html.split("</header>", 1)
    assert 'data-switch-language' in header
    assert ('href="/thu-nghiem/tour"' in header) == (deployment == "preview")
    assert 'href="/thu-nghiem/tour"' not in main
    assert re.findall(r'<a href="(/[^"]+)">', main.split('class="guest-options"')[1]
                      .split('</nav>')[0]) == [
                          "/tro-ly-huong-dan-vien", "/hanh-trinh", "/kham-pha", "/kho-nghe"]
    assert "Việt Nam – Vẻ đẹp bất tận" in main
    assert "Hiểu Việt Nam – Yêu Việt Nam – Khám phá Việt Nam" in re.sub(r"<[^>]+>", "", main)
    assert '© 2027 HDVIA.VN · Version 1.0' in main
    about = client.get("/gioi-thieu").text
    for anchor in ('tam-nhin', 'sang-lap', 'gia-tri'):
        assert f'href="/gioi-thieu#{anchor}"' in main and f'id="{anchor}"' in about
    assert 'id="query"' not in html and 'name="query"' not in html
    assert '<form' not in main and 'href="/dang-nhap?next=/"' in header
    assert all(f'/oauth/{provider}' not in html for provider in ('google', 'facebook', 'apple'))


@pytest.mark.parametrize("index,intent", enumerate(("ITINERARY","WEATHER","HISTORY","GUIDE_SCRIPT")))
def test_language_pair_goes_to_same_specialist_and_preserves_text(chat, index, intent):
    _, user = chat
    page = (Path(__file__).parents[1] / "templates/journey.html").read_text()
    pairs = re.findall(r'<button type="button" data-fill-example data-ui-en="([^"]+)">([^<]+)', page)
    assert len(pairs) == 4
    places = []
    for number, message in enumerate(pairs[index]):
        _, post = user(f"pair-{index}-{number}")
        answer = post(message)
        assert answer["message"] == message
        result = answer["result"]
        assert result["intent"] == intent
        if intent == "ITINERARY":
            assert len(result["days"]) == 3 and answer["replace_workspace"]
        places.append([p["name"] for p in result["places"]])
    assert places[0] and places[0] == places[1]
