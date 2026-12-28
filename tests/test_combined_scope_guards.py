"""Regression checks with synthetic records only. No signed or operational data."""
from copy import deepcopy
from datetime import datetime, timezone
import unicodedata

import pytest
from knowledge_recognition import recognize
from media_warehouse import inventory_subject
from qa import ledger_evidence
from qa.media_review_scope import _check_consistency
from qa.operational_evidence import (_legacy_route_fields, _scope, provider_review_scope,
                                     scoped_provider_answer, assess_operation)
from selfqa_catalog import fingerprint
from synthetic_ops import cases
from test_ledger_evidence import fake_records
from test_photo_audit_scope import AUDITS, check, record, adverse
from test_visit_feedback import TEXTS, fixture, run, answer_frozen, HOW

NOW = datetime(2025, 2, 2, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def stopped(monkeypatch):
    for name, value in (("VERCEL_ENV", "qa"), ("HDVIA_AUTOMATION_STOP", "1"),
                        ("HDVIA_PRODUCTION_LEDGER_READ", "0")):
        monkeypatch.setenv(name, value)


@pytest.fixture(scope="module")
def prompts():
    return {r["number"]: r for r in cases()}


@pytest.mark.parametrize("number", [30, 68, 106, 144, 182, 219, 256, 293])
@pytest.mark.parametrize("suffix", ["bị cấm lưu thông", "cấm xe qua lại", "ngừng khai thác",
                                   "tạm ngưng hoạt động", "đã dừng lưu thông", "tạm cấm đường",
                                   "bị phong tỏa", "cấm đi qua", "đang sửa chữa", "chưa mở lại",
                                   "CẤM LƯU THÔNG", unicodedata.normalize("NFD", "ngừng hoạt động")])
def test_detour_unavailable(prompts, number, suffix):
    entities = _scope(prompts[number]["question"])
    a, b = [s["name"] for s in entities]
    fact = f"Tuyến thay thế từ {a} đến {b} qua Cầu Mẫu"
    assert _legacy_route_fields(fact, entities) == {"alternative"}
    assert not _legacy_route_fields(fact + " " + suffix, entities)


@pytest.mark.parametrize("place", ["Núi Cấm", "Cầu Sông Cấm", "Đèo Mẫu"])
def test_keep_place_names(place):
    entities = _scope("Từ Đà Nẵng đến Hội An")
    assert _legacy_route_fields("Tuyến thay thế qua " + place, entities) == {"alternative"}


@pytest.fixture
def batch():
    return fake_records(NOW)


def metadata(batch):
    return {"records_sha256": ledger_evidence._hash(batch), "reviewed_at": NOW.isoformat(),
            "expires_at": "2025-02-02T00:03:00+00:00"}


@pytest.mark.parametrize("domain", ["CURRENT", "WEATHER", "FESTIVAL", "SERVICE", "SAFETY"])
@pytest.mark.parametrize("field", ["distance", "scope"])
def test_distance_is_not_a_nonroute_answer(batch, domain, field):
    row = next(r for r in batch["provider_receipts"] if r["domain"] == domain)
    row.update(field=field, fact="12 km")
    with pytest.raises(ValueError):
        ledger_evidence._records(batch, metadata(batch))


def test_delivery_and_reassessment_reject_wrong_subject_field(batch, prompts):
    q = prompts[31]["question"]
    row = next(r for r in batch["provider_receipts"] if r["request_sha256"] == fingerprint(q))
    row.update(field="distance", fact="12 km")
    with provider_review_scope([row], approved_sources={row["source_url"]}, serving_at=NOW):
        result = scoped_provider_answer(q, "WEATHER")
        assert result["data_status"] == "UNKNOWN"
        forged = dict(data_status="LIVE", operational_evidence=[row], subjects=_scope(q),
                      sources=[row["source_url"]], answer=row["fact"])
        assert assess_operation(q, "WEATHER", forged, NOW) is not None


def copies():
    q = AUDITS[0]
    eid = inventory_subject(recognize(q))["entity_id"]
    allowed = record(eid, "approved")
    withdrawn = adverse(record(eid, "withdrawn"), "RIGHTS_WITHDRAWN")
    for asset in [allowed, withdrawn]:
        asset["original_sha256"] = "3" * 64
        asset["content_review"]["original_sha256"] = asset["original_sha256"]
    return q, eid, allowed, withdrawn


def test_same_content_different_url_one_inventory():
    q, eid, ok, withdrawn = copies()
    assert check(q, eid, [ok])["media_evidence"] == [ok]
    assert check(q, eid, [ok, withdrawn]) is None


def test_same_content_different_url_multiple_inventories():
    _, _, ok, withdrawn = copies()
    _check_consistency({"a":{"assets":[ok]}, "b":{"assets":[deepcopy(ok)]}})
    with pytest.raises(ValueError):
        _check_consistency({"a":{"assets":[ok]}, "b":{"assets":[withdrawn]}})


@pytest.mark.parametrize("bad", [" ", "X"*64, "a"*63, 123, None, []])
def test_bad_original_digest(bad):
    q, eid, ok, _ = copies()
    ok["original_sha256"] = bad
    assert check(q, eid, [ok]) is None


def test_mismatched_review_digest():
    q, eid, ok, _ = copies()
    ok["content_review"]["original_sha256"] = "4" * 64
    assert check(q, eid, [ok]) is None


@pytest.mark.parametrize("question,expected", [
    ("Nếu thích hang động và cảnh quan, " + HOW, {"caves"}),
    ("Nếu thích lịch sử, " + HOW, {"history"}),
    ("Ở Đà Nẵng nên ưu tiên điểm nào nếu thích lịch sử?", {"history"}),
    ("Nên ưu tiên điểm nào ở Đà Nẵng nếu tôi thích hang động?", {"caves"}),
    ("Ở Đà Nẵng nên ưu tiên điểm nào nếu không thích lịch sử?", {"caves", "city"}),
    (HOW.rstrip("?") + " nếu muốn ngắm phố?", {"city"}),
])
def test_visit_preference_placement(answer_frozen, question, expected):
    rows = [fixture(text, k) for k, text in TEXTS.items()]
    result = run(answer_frozen, question, rows)
    assert result["intent"] == "TOURISM"
    assert result["data_status"] == "VERIFIED"
    assert {k for k, text in TEXTS.items() if text in result["answer"]} == expected


@pytest.mark.parametrize("field", ["alternative", "scope"])
@pytest.mark.parametrize("number", [30, 68, 106, 144, 182, 219, 256, 293])
def test_detour_receipt_rechecked_before_scoring(batch, prompts, field, number):
    q = prompts[number]["question"]
    row = next(r for r in batch["provider_receipts"] if r["request_sha256"] == fingerprint(q))
    row["field"] = field
    ledger_evidence._records(batch, metadata(batch))
    row["fact"] += " bị cấm lưu thông"
    with pytest.raises(ValueError):
        ledger_evidence._records(batch, metadata(batch))


@pytest.mark.parametrize("fault", ["reversed", "missing_duration", "mixed", "wrong_measure"])
def test_route_scope_at_inventory(batch, fault):
    row = next(r for r in batch["provider_receipts"] if r["domain"] == "ROUTE" and r["field"] == "scope")
    if fault == "reversed":
        row["subject_ids"].reverse()
    if fault == "missing_duration":
        row["fact"] = "Quãng đường dài 12 km"
    if fault == "mixed":
        batch["provider_receipts"].append(dict(row, field="distance", fact="12 km"))
    if fault == "wrong_measure":
        row.update(field="distance", fact="12 phút")
    with pytest.raises(ValueError):
        ledger_evidence._records(batch, metadata(batch))


# Only complete distance assertions conflict here. Distances within a weather
# observation can describe visibility, wind speed or the extent of a warning.
@pytest.mark.parametrize("fact", [
    "12 kilômét", "12 ki-lô-mét", "12 ki lô mét", "12 kilômet",
    "12 kilomet", "12 kilometres", "12km", "  12,5\u00a0KM. ",
    "Khoảng cách 12 km", "Khoảng cách: 12 km.", "Khoảng cách là 12,5 km",
    "Khoảng cách ước tính 12 km", "Quãng đường dài 12 km", "Cự ly: 12 km",
    "  KHOẢNG    CÁCH  :\t khoảng   12,5 KM .", "khoang cach: 12 km",
    unicodedata.normalize("NFD", "Khoảng cách là 12 kilômét."),
])
def test_distance_wording_in_open_weather_receipt(batch, prompts, fact):
    q = prompts[31]["question"]
    row = next(r for r in batch["provider_receipts"] if r["request_sha256"] == fingerprint(q))
    row.update(field="scope", fact=fact)
    with pytest.raises(ValueError):
        ledger_evidence._records(batch, metadata(batch))
    with provider_review_scope([row], approved_sources={row["source_url"]}, serving_at=NOW):
        assert scoped_provider_answer(q, "WEATHER")["data_status"] == "UNKNOWN"
        result = dict(data_status="LIVE", operational_evidence=[row], subjects=_scope(q),
                      sources=[row["source_url"]], answer=fact)
        assert assess_operation(q, "WEATHER", result, NOW) is not None


@pytest.mark.parametrize("fact", [
    "Nhiệt độ từ 22 đến 29 °C.", "22–29 °C", "Tầm nhìn 12 km.",
    "Tầm nhìn xa khoảng 12 kilômét.", "Tầm nhìn từ 8 đến 12 km.",
    "12–15 km", "12 km/h", "12km/h", "12 kilômét/giờ",
    "Gió mạnh 12–15 km/h.", "Mưa lớn trong phạm vi 12 km.",
    "12 mm", "12 m/s", "Khoảng 12 km/h.",
])
def test_weather_measurements_are_not_route_distances(batch, prompts, fact):
    q = prompts[31]["question"]
    row = next(r for r in batch["provider_receipts"] if r["request_sha256"] == fingerprint(q))
    row.update(field="scope", fact=fact)
    ledger_evidence._records(batch, metadata(batch))
    with provider_review_scope([row], approved_sources={row["source_url"]}, serving_at=NOW):
        result = scoped_provider_answer(q, "WEATHER")
        assert result["data_status"] == "LIVE" and result["answer"] == fact
        assert assess_operation(q, "WEATHER", result, NOW) is None
