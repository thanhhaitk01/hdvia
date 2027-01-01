import pytest
from qa.reconcile_profiles import _current, _trace, reconcile, ARCHIVE_BLOB, ARCHIVE_SHA256


def test_archive_and_revision_required():
    with pytest.raises(ValueError):
        reconcile(b"{}", [], [])
    row = {"knowledge_id": "qa:a", "revision": 1, "status": "REVOKED"}
    with pytest.raises(ValueError):
        _current([row, {**row, "revision": 2}])
    assert _trace(row, None, 1) == "unapproved"


def test_trace_cannot_drop_scope_or_move_citations():
    url = "https://example.org/paper"
    receipt = dict(source="Example", locator="Table 1", url=url)
    old = dict(knowledge_id="qa:a", entity_id="qa:place", entity="Place", revision=3,
               value="Example", status="VERIFIED", topic_id="topic:09", sources=[url],
               verification_method="MANUAL_AUTHORITATIVE_SOURCE_REVIEW", scope="Bounded",
               publication_status="APPROVED_FOR_PUBLICATION", provenance=[receipt])
    row = {**old, "revision": 1, "publication_authorized": True,
           "archive_lineage": dict(source_blob=ARCHIVE_BLOB, source_sha256=ARCHIVE_SHA256,
                                   row_number=2, original_topic_id="topic:09", approved_revision=3),
           "provenance": [dict(**receipt, entity_id="qa:place", topic_id="topic:09",
                               status="VERIFIED", revision=1)]}
    assert _trace(old, None, 2) == "missing"
    assert _trace(old, row, 2) == "matched"
    for delta in ({"entity_id": "other"}, {"value": "other"}, {"topic_id": "topic:12"},
                  {"scope": ""}, {"status": "REVOKED"}, {"revision": 4}, {"synthetic": True},
                  {"publication_authorized": False}, {"valid_from": "2099-01-01"},
                  {"provenance": [{**row["provenance"][0], "locator": "Other"}]}):
        assert _trace(old, {**row, **delta}, 2) == "review"
