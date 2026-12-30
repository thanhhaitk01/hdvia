"""A transport facility inside a city does not illustrate the whole city."""
import pytest

from image_entity_resolution import VerifiedImageResolver


AIRPORT = "File:2024 Da Nang International Airport (DAD) - international terminal - img 10.jpg"
CITY = "File:Da Nang skyline at dusk.jpg"
LOCATION = dict(lat=16.06, lon=108.22, require_geography=True)


class Photos:
    def __init__(self, *titles, caption=""):
        self.titles = titles
        self.caption = caption

    def image(self, name):
        pages = {}
        for index, title in enumerate(self.titles):
            meta = {"LicenseShortName": {"value": "CC BY 4.0"},
                    "Artist": {"value": "Photographer"},
                    "ObjectName": {"value": self.caption}}
            pages[str(index)] = {
                "title": title, "coordinates": [{"lat": 16.06, "lon": 108.22}],
                "imageinfo": [{"url": f"https://commons.example/{index}.jpg", "extmetadata": meta}]}
        return {"data": {"query": {"pages": pages}}}


@pytest.mark.parametrize("title", [
    AIRPORT, "File:Nhà ga quốc tế Đà Nẵng.jpg", "File:Sân_bay_Đà_Nẵng.jpg",
    "File:Da Nang railway station.jpg", "File:Bến xe Đà Nẵng.jpg",
    "File:Cảng hàng không quốc tế Đà Nẵng.jpg", "File:Ga_Đà_Nẵng.jpg",
])
def test_city_rejects_facility_even_with_exact_coordinates(title):
    result = VerifiedImageResolver(Photos(title)).resolve("Đà Nẵng", **LOCATION)
    assert not result["ok"] and result["image_url"] is None


def test_object_caption_binds_the_subject_of_a_generic_photo():
    result = VerifiedImageResolver(Photos("File:Da Nang.jpg", caption="Da Nang airport terminal")).resolve(
        "Đà Nẵng", **LOCATION)
    assert not result["ok"]


def test_city_prefers_city_photo_over_a_facility():
    result = VerifiedImageResolver(Photos(AIRPORT, CITY)).resolve("Đà Nẵng", **LOCATION)
    assert result["ok"] and result["title"] == CITY


def test_explicit_airport_query_still_allows_airport():
    result = VerifiedImageResolver(Photos(AIRPORT)).resolve("Da Nang International Airport", **LOCATION)
    assert result["ok"] and result["title"] == AIRPORT


def test_vietnamese_station_name_does_not_confuse_food_and_transport():
    from image_entity_resolution import _compatible_subject
    assert _compatible_subject("Ga Đà Nẵng", {"title": "File:Da Nang railway station.jpg"})
    assert _compatible_subject("Gà Hội An", {"title": "File:Gà Hội An.jpg"})


def test_facility_is_rejected_before_ranking_and_wikidata_fallback():
    class WithEntity(Photos):
        def wikidata_entity(self, qid):
            def fact(value):
                return {"mainsnak": {"datavalue": {"value": value}}}
            claims = {"P625": [fact({"latitude": 16.06, "longitude": 108.22})], "P18": [fact(AIRPORT)]}
            return {"ok": True, "data": {"entities": {qid: {"claims": claims}}}}

        def image_exact(self, title):
            return Photos(title).image(title)

    result = VerifiedImageResolver(WithEntity(CITY)).resolve(
        "Đà Nẵng", entity={"wikidata": {"id": "Q25282"}}, **LOCATION)
    assert result["ok"] and result["title"] == CITY


@pytest.mark.parametrize("title,caption", [
    ("File:2024 Ga Đà Nẵng.jpg", ""),
    ("File:Da Nang Station.jpg", ""),
    ("File:Da Nang skyline.jpg", "Cổng chính Ga Đà Nẵng"),
    ("File:Đà Nẵng - cổng Ga Đà Nẵng.jpg", ""),
])
def test_city_rejects_station_after_prefix_and_inside_caption(title, caption):
    result = VerifiedImageResolver(Photos(title, caption=caption)).resolve("Đà Nẵng", **LOCATION)
    assert not result["ok"] and result["image_url"] is None
