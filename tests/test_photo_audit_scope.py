"""Synthetic photo inventories. No remote source, file or grant is used."""
import os
from unittest.mock import patch

import pytest
from qa.media_review_scope import _digest, media_review_scope, reviewed_media_answer
from test_media_inventory_decisions import WHEN, SOURCE, _asset, adverse as make_finding
from selfqa_catalog import catalog, fingerprint
from media_warehouse import inventory_subject, is_inventory_request
from knowledge_recognition import recognize

AUDITS = [q for q in catalog() if is_inventory_request(q)]


@pytest.fixture(autouse=True)
def isolated_media_environment():
    # Mirror the upstream inventory suite. Keep the real isolation guard.
    with patch.dict(os.environ, {"VERCEL_ENV": "qa", "HDVIA_AUTOMATION_STOP": "1",
                                 "HDVIA_PRODUCTION_LEDGER_READ": "0"}, clear=True):
        yield


def check(question, eid, rows):
    receipt = dict(request_sha256=fingerprint(question), entity_id=eid, assets=rows,
                   inventory_sha256=_digest(rows), complete_inventory=True,
                   scope='EXACT_REQUEST_SNAPSHOT', checked_at=WHEN.isoformat())
    with media_review_scope([receipt], allowed_sources={SOURCE}, instant=WHEN):
        return reviewed_media_answer(question, instant=WHEN)


def record(eid, label, kind="image"):
    row = dict(_asset(label, kind), entity_id=eid)
    rebind(row)
    return row


def adverse(row, decision, eid=None):
    return make_finding(row, decision, eid or row["entity_id"])


def rebind(row):
    bound = {k: row[k] for k in ("media_id", "entity_id", "revision", "media_url", "source_url", "kind")}
    row["content_review"]["binding_sha256"] = _digest(bound)


@pytest.mark.parametrize("q", AUDITS)
def test_keep_own_photo_and_report_own_label_dispute(q):
    eid = inventory_subject(recognize(q))["entity_id"]
    rows = [record(eid, "correct"), adverse(record(eid, "disputed"), "WRONG_SUBJECT")]
    r = check(q, eid, rows)
    assert [e["media_id"] for e in r["media_evidence"]] == ["correct"]
    assert r["inventory_findings"] == [dict(media_id="disputed", decision="WRONG_SUBJECT")]


@pytest.mark.parametrize("q", AUDITS)
@pytest.mark.parametrize("kind,elsewhere,decision", [
    ("video", False, None), ("video", False, "SOURCE_UNCONFIRMED"),
    ("image", True, "WRONG_SUBJECT"), ("image", True, "SOURCE_UNCONFIRMED"),
    ("image", True, "RIGHTS_WITHDRAWN"), ("other", False, "RIGHTS_WITHDRAWN"),
])
def test_no_mixed_or_external_inventory(q, kind, elsewhere, decision):
    eid = inventory_subject(recognize(q))["entity_id"]
    row = record("dst:qa-other" if elsewhere else eid, "other", kind)
    if decision:
        row = adverse(row, decision)
    assert check(q, eid, [row]) is None
    mixed = check(q, eid, [record(eid, "correct"), row])
    if kind == "video":
        assert mixed["inventory_findings"] == []
        assert "1 hồ sơ ảnh lưu, 1 hồ sơ đủ quyền hiển thị" in mixed["answer"]
        assert [r["media_id"] for r in mixed["media_evidence"]] == ["correct"]
    else:
        assert mixed is None


@pytest.mark.parametrize("fields", [
    {"revision": False}, {"revision": 0}, {"revision": "1"}, {"media_id": "   "},
    {"media_id": ["qa"]}, {"media_id": 91}, {"media_id": "x\ny"}, {"kind": []},
])
def test_invalid_finding_does_not_get_counted(fields):
    q = AUDITS[0]
    eid = inventory_subject(recognize(q))["entity_id"]
    row = adverse(dict(record(eid, "held"), **fields), "RIGHTS_WITHDRAWN")
    assert check(q, eid, [row]) is None


@pytest.mark.parametrize("fields", [{"license": "   "}, {"locator": "  "},
                                    {"content_review": "not a review"}, {"kind": {}}])
def test_malformed_display_metadata_not_evidence(fields):
    q = AUDITS[0]
    eid = inventory_subject(recognize(q))["entity_id"]
    row = dict(record(eid, "photo"), **fields)
    assert check(q, eid, [row]) is None


@pytest.mark.parametrize("q", AUDITS)
def test_wrong_subject_exception_requires_quarantine_and_bound_decision(q):
    eid = inventory_subject(recognize(q))["entity_id"]
    held = dict(record("dst:qa-other", "held"), state="QUARANTINED")
    for decision in ("SOURCE_UNCONFIRMED", "RIGHTS_WITHDRAWN"):
        assert check(q, eid, [adverse(dict(held), decision)]) is None
    mislabel = adverse(dict(held), "WRONG_SUBJECT", eid)
    result = check(q, eid, [mislabel])
    assert not result["media_evidence"]
    assert result["inventory_findings"] == [{"media_id": "held", "decision": "WRONG_SUBJECT"}]
    mislabel["entity_id"] = "dst:changed"
    assert check(q, eid, [mislabel]) is None


@pytest.mark.parametrize("alias", [
    "https://example.invalid/held", "https://EXAMPLE.INVALID:443/held#thumbnail",
])
@pytest.mark.parametrize("kind", ["image", "video"])
def test_revoked_file_cannot_be_listed_again(alias, kind):
    q = AUDITS[0]
    eid = inventory_subject(recognize(q))["entity_id"]
    held = adverse(record(eid, "held", kind), "RIGHTS_WITHDRAWN")
    again = record(eid, "another")
    again["media_url"] = alias
    rebind(again)
    assert check(q, eid, [held, again]) is None


@pytest.mark.parametrize("q", AUDITS)
def test_file_review_cannot_change_kind(q):
    eid = inventory_subject(recognize(q))["entity_id"]
    changed = record(eid, "changed", "video")
    changed["kind"] = "image"
    assert check(q, eid, [changed]) is None


@pytest.mark.parametrize("q", AUDITS)
def test_decision_not_transferable_between_inventories_or_types(q):
    eid = inventory_subject(recognize(q))["entity_id"]
    held = dict(record("dst:qa-other", "held"), state="QUARANTINED")
    review = adverse(held, "WRONG_SUBJECT", eid)
    assert check(q, eid, [review])["inventory_findings"]
    for other_q in AUDITS:
        other_eid = inventory_subject(recognize(other_q))["entity_id"]
        if other_eid != eid:
            assert check(other_q, other_eid, [review]) is None
    other = dict(review, kind="video")
    assert check(q, eid, [other, record(eid, "ok")]) is None
    review["inventory_review"]["decision"] = "SOURCE_UNCONFIRMED"
    assert check(q, eid, [review]) is None


def snapshots(row1, row2):
    from test_media_inventory_decisions import AUDIT, LATEST
    return [dict(request_sha256=fingerprint(q), entity_id="dst:hue", assets=[r],
                 inventory_sha256=_digest([r]), complete_inventory=True,
                 complete_comparison=True, scope="EXACT_REQUEST_SNAPSHOT", checked_at=WHEN.isoformat())
            for q, r in [(AUDIT, row1), (LATEST, row2)]]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("conflict", ["decision", "file", "id"])
def test_prevent_conflicting_receipts_in_same_review(reverse, conflict):
    first = adverse(record("dst:hue", "photo"), "RIGHTS_WITHDRAWN")
    second = record("dst:hue", "photo")
    if conflict == "file":
        second["media_id"] = "alias"
    elif conflict == "id":
        second["media_url"] = "https://example.invalid/elsewhere"
    rebind(second)
    entries = snapshots(first, second)
    if reverse:
        entries.reverse()
    with pytest.raises(ValueError, match="Conflicting media records"):
        with media_review_scope(entries, allowed_sources={SOURCE}, instant=WHEN):
            pass


def test_identical_reviewed_photo_can_be_used_in_two_answers():
    from test_media_inventory_decisions import AUDIT, LATEST
    row = record("dst:hue", "photo")
    with media_review_scope(snapshots(row, row), allowed_sources={SOURCE}, instant=WHEN):
        for q in (AUDIT, LATEST):
            assert reviewed_media_answer(q, instant=WHEN)["media_evidence"] == [row]


@pytest.mark.parametrize("role", ["content", "inventory"])
def test_untyped_bindings_cannot_be_transferred_from_earlier_review(role):
    q = AUDITS[0]
    eid = inventory_subject(recognize(q))["entity_id"]
    row = record(eid, "held")
    if role == "inventory":
        row = adverse(row, "RIGHTS_WITHDRAWN")
    old = {key: row[key] for key in ("media_id", "entity_id", "revision", "media_url", "source_url")}
    row[role + "_review"]["binding_sha256"] = _digest(old)
    assert check(q, eid, [row]) is None
