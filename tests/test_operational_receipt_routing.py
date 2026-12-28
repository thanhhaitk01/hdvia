"""Synthetic provider replay through the engine, without opening any provider."""
from datetime import datetime, timezone

import pytest

from conversation_engine import ConversationIntelligenceEngine
from journey_engine.engine import CACHED_PLACES_BY_NAME
from knowledge_recognition import recognize
from qa.operational_evidence import _coordinates, provider_review_scope, scoped_provider_answer
from self_qa_loop import evaluate_case
from selfqa_catalog import fingerprint
from selfqa_feedback_loop import offline


WHEN = datetime(2026, 12, 26, 16, tzinfo=timezone.utc)
URL = "https://example.invalid/reviewed-operational-source"
EVENTS = "Ở Huế có lịch sự kiện sắp tới nào?"
VISITS = "Ở Huế, các hạn chế tham quan trước chuyến đi là gì?"
ROUTE = "Từ Quảng Ngãi tới Đà Nẵng bao xa và mất bao lâu?"
WEATHER = "Thời tiết tại Quảng Ngãi hôm nay thế nào?"


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for key in ("VERCEL", "DATABASE_URL", "POSTGRES_URL", "HDVIA_PRODUCTION_KNOWLEDGE_READ_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    with offline():
        yield


def receipt(q, domain, fact, field="scope", **changes):
    entities = recognize(q)["entities"]
    return dict(receipt_id=domain + "-" + field, domain=domain, provider_revision="test-revision",
                request_sha256=fingerprint(q), subject_ids=[e["entity_id"] for e in entities],
                source_url=URL, field=field, status="AUTHORIZED", transport_status=200,
                observed_at="2026-12-26T15:50:00+00:00", valid_from="2026-12-26T15:00:00+00:00",
                valid_to="2026-12-26T18:00:00+00:00", fact=fact, **changes)


def answer(q):
    return ConversationIntelligenceEngine().answer(q, allow_inline_research=False)


@pytest.mark.parametrize("domain,q,intent,fact", [
    ("EVENT", EVENTS, "CURRENT_EVENTS", "Sự kiện thử tại Huế diễn ra lúc 23 giờ ở sân khấu mẫu."),
    ("FESTIVAL", EVENTS, "CURRENT_EVENTS", "Lễ hội thử tại Huế diễn ra lúc 23 giờ ở sân khấu mẫu."),
    ("SAFETY", VISITS, "TOURISM_MANAGEMENT", "Hạn chế tham quan thử tại Huế áp dụng từ 23 giờ."),
])
def test_only_the_exact_receipt_domain_is_served(domain, q, intent, fact):
    row = receipt(q, domain, fact)
    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
        result = answer(q)
        assert result["intent"] == intent and result["operational_evidence"] == [row]
        assert evaluate_case(q, domain, result, review_time=WHEN)["ok"]
        if domain in {"EVENT", "FESTIVAL"}:
            other = "EVENT" if domain == "FESTIVAL" else "FESTIVAL"
            assert not evaluate_case(q, other, result, review_time=WHEN)["ok"]
    assert scoped_provider_answer(q, intent) is None


@pytest.mark.parametrize("q,domain,mutation", [
    (EVENTS, "FESTIVAL", {"transport_status": 429}),
    (EVENTS, "FESTIVAL", {"subject_ids": ["dst:da-nang"]}),
    (VISITS, "SAFETY", {"request_sha256": fingerprint(EVENTS)}),
    (VISITS, "SAFETY", {"valid_to": WHEN.isoformat()}),
    (VISITS, "SAFETY", {"status": "REVOKED"}),
])
def test_replay_rejects_invalid_receipts(q, domain, mutation):
    row = receipt(q, domain, "Mẫu bị chặn.")
    row.update(mutation)
    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
        assert answer(q)["data_status"] == "UNKNOWN"


def test_no_merging_across_domains_and_no_general_licensing_fallback():
    permits = "Quy định cấp giấy phép du lịch ở Huế?"
    rows = [receipt(EVENTS, "EVENT", "Sự kiện thử."), receipt(EVENTS, "FESTIVAL", "Lễ hội thử."),
            receipt(permits, "SAFETY", "Cảnh báo thử.")]
    with provider_review_scope(rows, approved_sources={URL}, serving_at=WHEN):
        assert answer(EVENTS)["data_status"] == "UNKNOWN"
        assert scoped_provider_answer(permits, "TOURISM_MANAGEMENT") is None


def test_mutating_returned_evidence_cannot_change_the_snapshot():
    row = receipt(EVENTS, "FESTIVAL", "Lễ hội thử tại Huế diễn ra lúc 23 giờ ở sân khấu mẫu.")
    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
        result = answer(EVENTS)
        changed = result["operational_evidence"][0]
        changed["fact"] = result["answer"] = "Lễ hội thử tại Huế diễn ra lúc 22 giờ ở sân khấu mẫu."
        assert not evaluate_case(EVENTS, "FESTIVAL", result, review_time=WHEN)["ok"]
        changed["subject_ids"].clear()
        assert answer(EVENTS)["operational_evidence"] == [row]


@pytest.mark.parametrize("q,domain", [(ROUTE, "ROUTE"), (WEATHER, "WEATHER")])
def test_local_journey_point_still_requires_exact_ordered_provider_coordinates(q, domain):
    coords = [list(CACHED_PLACES_BY_NAME["quảng ngãi"][1:])]
    if domain == "ROUTE":
        coords.append(list(CACHED_PLACES_BY_NAME["đà nẵng"][1:]))
        rows = [receipt(q, domain, "Tuyến thử từ Quảng Ngãi đến Đà Nẵng dài 100 km.", "distance"),
                receipt(q, domain, "Tuyến thử mất 2 giờ.", "duration")]
    else:
        rows = [receipt(q, domain, "Thời tiết thử tại Quảng Ngãi có mưa nhẹ từ 23 giờ.")]
    for points in [None, coords[::-1] if domain == "ROUTE" else [[0, 0]], coords]:
        records = [dict(row, coordinates=points) for row in rows] if points is not None else rows
        with provider_review_scope(records, approved_sources={URL}, serving_at=WHEN):
            result = answer(q)
            if points == coords:
                assert result["operational_evidence"] == records
                assert evaluate_case(q, domain, result, review_time=WHEN)["ok"]
            else:
                assert result["data_status"] == "UNKNOWN"


def test_never_borrow_a_point_for_an_area_another_id_or_partial_coordinates(monkeypatch):
    [hub] = recognize("Quảng Ngãi")["entities"]
    assert _coordinates(recognize("Tỉnh Quảng Ngãi")["entities"]) is None
    for changes in ({"entity_id": "dst:other"}, {"lat": 15.0}, {"route_ready": False},
                    {"display_only": True}, {"coordinate_scope": "AREA_ONLY"}):
        assert _coordinates([{**hub, **changes}]) is None
    monkeypatch.delitem(CACHED_PLACES_BY_NAME, "quảng ngãi")
    assert _coordinates([hub]) is None


def test_combined_route_receipt_through_answer_entrypoint_needs_exact_scope():
    coords = [list(CACHED_PLACES_BY_NAME[name][1:]) for name in ("quảng ngãi", "đà nẵng")]
    for points, fact, expected in (
        (coords, "Tuyến mẫu dài 100 km, mất 2 giờ.", "LIVE"),
        (coords, "Tuyến mẫu dài 100 km.", "UNKNOWN"),
        (coords, "Tuyến mẫu dài 90 km, khởi hành lúc 7 giờ.", "UNKNOWN"),
        (coords, "Quãng đường 90 km. Cập nhật lúc 8 giờ 30 phút.", "UNKNOWN"),
        (coords, "Thời gian đi 2 giờ, tốc độ tối đa 80 km/h.", "UNKNOWN"),
        (coords, "Quãng đường: 90,5 km; thời gian di chuyển: 2 giờ 15 phút.", "LIVE"),
        (coords, "Tuyến mẫu dài 90 km. Làm thủ tục mất 2 giờ.", "UNKNOWN"),
        (coords, "Tuyến mẫu dài 90 km. Chờ phà mất 30 phút.", "UNKNOWN"),
        (coords, "Tuyến mẫu dài 90 km. Đổi vé mất 30 phút.", "UNKNOWN"),
        (coords, "Đường hầm dài 2 km. Thời gian di chuyển cả tuyến mất 2 giờ.", "UNKNOWN"),
        (coords, "Chiều dài tuyến 90 km, thời gian di chuyển 2 giờ.", "LIVE"),
        (coords, "Chiều dài 90 km và thời gian di chuyển 2 giờ.", "LIVE"),
        (coords, "Tuyến mẫu dài 90 km, mất 2 giờ. Không thu phí.", "LIVE"),
        (coords, "Tuyến thử Quảng Ngãi đến Đà Nẵng dài 90 km, mất 2 giờ.", "LIVE"),
        (coords, "Tuyến thử Đà Nẵng đến Quảng Ngãi dài 90 km, mất 2 giờ.", "UNKNOWN"),
        (coords, "Quãng đường 90 km, mất 2 giờ nhưng chỉ tính đoạn đầu.", "UNKNOWN"),
        (coords[::-1], "Tuyến mẫu dài 100 km, mất 2 giờ.", "UNKNOWN"),
    ):
        row = receipt(ROUTE, "ROUTE", fact, coordinates=points)
        with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
            result = answer(ROUTE)
            assert result["data_status"] == expected
            if expected == "LIVE":
                assert result["operational_evidence"] == [row]
                assert evaluate_case(ROUTE, "ROUTE", result, review_time=WHEN)["ok"]


@pytest.mark.parametrize("request_text", [
    "bao xa và mất bao lâu", "bao nhiêu km và mất bao lâu",
    "bao xa và mất bao nhiêu phút", "bao nhiêu km và mất bao nhiêu phút",
])
@pytest.mark.parametrize("fact,valid", [
    ("Tuyến từ Huế đến Đà Nẵng dài 90 km, mất 2 giờ.", True),
    ("Quãng đường 90 km.", False),
    ("Mất 2 giờ.", False),
    ("Tuyến từ Đà Nẵng đến Huế dài 90 km, mất 2 giờ.", False),
    ("Khởi hành lúc 7 giờ.", False),
])
def test_route_units_through_engine_and_independent_assessment(request_text, fact, valid):
    from qa.operational_evidence import assess_operation

    q = f"Từ Huế đến Đà Nẵng {request_text}?"
    entities = recognize(q)["entities"]
    assert [e["entity_id"] for e in entities] == ["dst:hue", "dst:da-nang"]
    coords = [list(CACHED_PLACES_BY_NAME[name][1:]) for name in ("huế", "đà nẵng")]
    assert _coordinates(entities) == coords
    row = receipt(q, "ROUTE", fact, coordinates=coords)
    alleged = dict(data_status="LIVE", subjects=entities, sources=[URL],
                   operational_evidence=[row], answer=fact, knowledge_evidence=[])
    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
        result = answer(q)
        assert result["intent"] == "ROUTE"
        assert result["data_status"] == ("LIVE" if valid else "UNKNOWN")
        assert evaluate_case(q, "ROUTE", result, review_time=WHEN)["ok"] is valid
        assert (assess_operation(q, "ROUTE", alleged, WHEN) is None) is valid


@pytest.mark.parametrize("request_text,fact", [
    ("bao nhiêu km", "Quãng đường 90 km."),
    ("mất bao nhiêu phút", "Mất 2 giờ."),
    ("mất mấy tiếng", "Thời gian di chuyển 2 giờ."),
    ("bao nhiêu ki-lô-mét", "Chiều dài tuyến 90 km."),
])
def test_engine_keeps_a_single_route_quantity(request_text, fact):
    q = f"Từ Huế đến Đà Nẵng {request_text}?"
    coords = [list(CACHED_PLACES_BY_NAME[name][1:]) for name in ("huế", "đà nẵng")]
    row = receipt(q, "ROUTE", fact, coordinates=coords)
    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
        result = answer(q)
        assert result["intent"] == "ROUTE"
        assert result["data_status"] == "LIVE"
        assert result["operational_evidence"] == [row]


_ROUTE_COMPONENTS = (
    ("bao xa", "Quãng đường 90 km."),
    ("mất bao lâu", "Mất 2 giờ."),
    ("khởi hành lúc mấy giờ", "Khởi hành lúc 7 giờ."),
    ("đến nơi lúc mấy giờ", "Đến nơi lúc 9 giờ."),
    ("có tuyến thay thế nào", "Có tuyến thay thế qua điểm trung chuyển."),
)


def _schedule_checks():
    for question, _ in _ROUTE_COMPONENTS:
        for role, fact in _ROUTE_COMPONENTS:
            yield question, fact, role == question
    for question, complete in (
            ("bao xa và khởi hành lúc mấy giờ", "Quãng đường 90 km, khởi hành lúc 7 giờ."),
            ("mất bao lâu và đến nơi lúc mấy giờ", "Mất 2 giờ, đến nơi lúc 9 giờ."),
            ("bao nhiêu km và có tuyến thay thế nào", "Quãng đường 90 km. Có tuyến thay thế qua điểm trung chuyển.")):
        for partial in ("Quãng đường 90 km.", "Mất 2 giờ.", "Quãng đường 90 km, mất 2 giờ."):
            yield question, partial, False
        yield question, complete, True
    yield "mấy giờ xe xuất phát và mấy giờ tới nơi", "Xe xuất phát lúc 7 giờ. Tới nơi lúc 9 giờ.", True
    yield "khi nào đến bến", "Xuất phát lúc 7 giờ.", False
    yield "có đường đi khác nào", "Đường đi khác qua bến trung chuyển.", True


@pytest.mark.parametrize("request_text,fact,valid", list(_schedule_checks()))
def test_route_schedule_and_alternative_answer_each_requested_role(request_text, fact, valid):
    from qa.operational_evidence import assess_operation

    q = f"Từ Huế đến Đà Nẵng {request_text}?"
    entities = recognize(q)["entities"]
    assert [e["entity_id"] for e in entities] == ["dst:hue", "dst:da-nang"]
    row = receipt(q, "ROUTE", fact, coordinates=_coordinates(entities))
    assert row["coordinates"] is not None
    alleged = dict(data_status="LIVE", subjects=entities, sources=[URL],
                   operational_evidence=[row], answer=fact, knowledge_evidence=[])
    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
        result = answer(q)
        assert result["intent"] == "ROUTE"
        assert result["data_status"] == ("LIVE" if valid else "UNKNOWN")
        assert (assess_operation(q, "ROUTE", alleged, WHEN) is None) is valid
        if valid:
            assert result["operational_evidence"] == [row]
        else:
            assert not result.get("operational_evidence") and not result.get("sources")
