"""Only a private editorial link. No claim text or year is compared to an answer."""
import json

import pytest

from qa import curated_gap_review as gaps
from qa.reference_source_registry import URLS
from selfqa_catalog import fingerprint, reference_catalog
from test_curated_knowledge import note  # noqa: F401


def gap(code):
    query, = [q for k, q, ctx in reference_catalog() if k == code and not ctx]
    return {fingerprint(query): [("reference", code)]}


def card(note, code, owner, title):
    return note(owner, "topic:16/inscription", review_id="synthetic", domain="HERITAGE_INSCRIPTION",
                question=f"UNESCO công nhận {title} khi nào?", answer="Private note",
                sources=[{"url": URLS[code] + "/"}, {"url": "https://example.invalid/"}])


@pytest.mark.parametrize("code,owner,title", [
    ("unesco-948", "Phố cổ Hội An", "Đô thị cổ Hội An"),
    ("unesco-678", "Huế", "Quần thể di tích Cố đô Huế"),
    ("unesco-949", "Mỹ Sơn", "Thánh địa Mỹ Sơn"),
])
def test_alternate_inscription_wording_remains_review_only(note, code, owner, title):
    entry = card(note, code, owner, title)
    work = list(gaps._routes([entry], gap(code), {}))
    assert work == [{"review_id": "synthetic", "action": "REVIEW_INSCRIPTION_SCOPE", "reference": code}]
    assert "Private" not in json.dumps(work)
    assert next(gaps._routes([entry], {}, {}))["action"] == "REVIEW_ORIGINAL_SCOPE"


def test_inscription_review_rejects_cross_scope_ambiguity_and_relabelled_sources(note):
    code = "unesco-678"
    entry = card(note, code, "Huế", "Quần thể di tích Cố đô Huế")
    rows = gap(code)
    for change in ({"topic_id": "topic:16"}, {"domain": "CULTURE"},
                   {"question": "UNESCO công nhận Huế khi nào?"},
                   {"question": "UNESCO công nhận Thánh địa Mỹ Sơn khi nào?"},
                   {"question": "Quần thể di tích Cố đô Huế được UNESCO ghi danh năm 2000, đúng không?"},
                   {"question": "UNESCO công nhận Quần thể di tích Cố đô Huế khi nào và ở đâu?"},
                   {"sources": [{"url": URLS[code] + "?redirect=1"}]},
                   {"sources": entry["sources"] + [{"url": URLS["unesco-948"]}]},
                   {"sources": [{"url": URLS["unesco-949"]}]}):
        assert next(gaps._routes([entry | change], rows, {}))["action"] == "REVIEW_ORIGINAL_SCOPE"
    duplicate = entry | {"claim_slot": "sample:two", "review_id": "sample2",
                         "question": "UNESCO ghi danh Quần thể di tích Cố đô Huế năm nào?"}
    assert all(item["action"] == "REVIEW_ORIGINAL_SCOPE" for item in gaps._routes([entry, duplicate], rows, {}))
    assert next(gaps._routes([entry], gap("unesco-949"), {}))["action"] == "REVIEW_ORIGINAL_SCOPE"
