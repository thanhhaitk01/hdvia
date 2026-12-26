"""Verify origin, scope and revision before counting an online recheck."""
from unittest.mock import patch

import pytest

from learning_recheck import introduction, reviewed_answer, traceable


@pytest.fixture
def source():
    with patch("learning_recheck.has_public_evidence", return_value=True), \
            patch("learning_recheck.claim_source_urls", return_value=["https://example.invalid/source"]):
        yield dict(entity="Địa điểm", entity_id="dst:test", topic_id="topic:18",
                   question="Giới thiệu về địa điểm?", status="VERIFIED",
                   knowledge_id="local:test", revision=1, origin_candidate_ids=[7],
                   publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
                   value="Dữ kiện kiểm thử")


@pytest.mark.parametrize("change", [
    {"revision": True}, {"revision": -1}, {"revision": "1"}, {"origin_candidate_ids": [True]},
    {"origin_candidate_ids": [7,7]}, {"origin_candidate_ids": [-1]}, {"origin_candidate_ids": "7"},
    {"origin_candidate_ids": [0]}, {"origin_candidate_ids": ["7"]}])
def test_reject_invalid_lineage(source, change):
    source.update(change)
    recognition = dict(purpose="LOOKUP", entities=[{"entity_id":"dst:test"}])
    assert introduction(source["question"], recognition, [source]) is None


@pytest.mark.parametrize("change", [
    {"source_urls": ["https://example.invalid/source","https://example.invalid/other"]},
    {"status": "REVOKED"}, {"claim_revisions": [{"knowledge_id": "local:test","revision": True}]},
    {"source_urls": None}, {"claim_revisions": None}])
def test_recheck_rejects_inconsistent_evidence(source, change):
    response = reviewed_answer(source)
    assert traceable(response, source)
    response["knowledge_evidence"][0].update(change)
    assert not traceable(response, source)
