"""Pinned source policy for content diagnostics and independent web review."""

VERSION = "hdvia-reference-sources-v1"
URLS = {
    "unesco-948": "https://whc.unesco.org/en/list/948",
    "unesco-678": "https://whc.unesco.org/en/list/678",
    "unesco-949": "https://whc.unesco.org/en/list/949",
    "hue-festival-culture": (
        "https://svhttdl.hue.gov.vn/tin-chuyen-trang-phong-trao/"
        "cac-le-hoi-van-hoa-tren-dia-ban-thanh-pho-hue.html"
    ),
    "coastal-community-evidence": "https://vietnam.travel/things-to-do/da-nang-itinerary/",
    "bridge-overview": (
        "https://khamphadisan.com.vn/cau-ngoi-thanh-toan-doc-dao-kien-truc-thuong-gia-ha-kieu/"
    ),
}
URLS["bridge-locality-architecture"] = URLS["bridge-overview"]


def allowed_urls(case_id):
    url = URLS.get(case_id)
    if url is None:
        return frozenset()
    if case_id.startswith("unesco-"):
        return frozenset((url, url + "/"))
    return frozenset((url,))
