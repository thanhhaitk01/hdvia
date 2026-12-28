"""Synthetic provider replay through the engine, without opening any provider."""
from datetime import datetime, timezone

import unittest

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


def _grade_live_route(row, result):
    from qa.operational_evidence import assess_operation

    assert result["data_status"] == "LIVE"
    assert result["operational_evidence"] == [row]
    assert result["answer"] == row["fact"]
    assert assess_operation(ROUTE, "ROUTE", result, WHEN) is None
    return evaluate_case(ROUTE, "ROUTE", result, review_time=WHEN)


def test_combined_route_receipt_through_answer_entrypoint_needs_exact_scope():
    coords = [list(CACHED_PLACES_BY_NAME[name][1:]) for name in ("quảng ngãi", "đà nẵng")]
    anonymous = 0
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
                verdict = _grade_live_route(row, result)
                # Ordered coordinates establish the receipt scope, but riders
                # also need to see the route in the delivered wording.
                if "Quảng Ngãi" not in fact and "Đà Nẵng" not in fact:
                    anonymous += 1
                    assert not verdict["ok"]
                    assert verdict["failures"] == ["place_context_missing"]
                else:
                    assert fact.index("Quảng Ngãi") < fact.index("Đà Nẵng")
                    assert verdict["ok"], verdict
    assert anonymous == 5


@pytest.mark.parametrize("fact", [
    "Tuyến mẫu từ Quảng Ngãi đến Đà Nẵng dài 100 km, mất 2 giờ.",
    "Tuyến từ Quảng Ngãi đến Đà Nẵng dài 90,5 km; thời gian di chuyển: 2 giờ 15 phút.",
    "Tuyến đường từ Quảng Ngãi đến Đà Nẵng dài 90 km, thời gian di chuyển 2 giờ.",
    "Tuyến từ Quảng Ngãi đến Đà Nẵng dài 90 km và thời gian di chuyển 2 giờ.",
    "Tuyến mẫu từ Quảng Ngãi đến Đà Nẵng dài 90 km, mất 2 giờ. Không thu phí.",
])
def test_named_combined_route_receipt_passes_delivery_review(fact):
    # Each positive control starts with an independently worded fixture.
    # The engine must not add a route label after admission.
    coords = [list(CACHED_PLACES_BY_NAME[name][1:]) for name in ("quảng ngãi", "đà nẵng")]
    row = receipt(ROUTE, "ROUTE", fact, coordinates=coords)
    with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
        result = answer(ROUTE)
        verdict = _grade_live_route(row, result)
        assert result["answer"].index("Quảng Ngãi") < result["answer"].index("Đà Nẵng")
        assert verdict["ok"], verdict


_ROUTE_COMPONENTS = (
    ("bao xa", "Quãng đường 90 km."),
    ("mất bao lâu", "Mất 2 giờ."),
    ("khởi hành lúc mấy giờ", "Khởi hành lúc 7 giờ."),
    ("đến nơi lúc mấy giờ", "Đến nơi lúc 9 giờ."),
    ("có tuyến thay thế nào", "Có tuyến thay thế qua điểm trung chuyển."),
)


def _route_replays():
    # Standalone legacy statements. The sixth receipt has reversed coordinates.
    for fact, valid in (
        ("Tuyến mẫu dài 90 km, mất 2 giờ.", True),
        ("Tuyến mẫu dài 90 km.", False),
        ("Tuyến mẫu dài 90 km, khởi hành lúc 7 giờ.", False),
        ("Quãng đường 90 km. Cập nhật lúc 8 giờ 30 phút.", False),
        ("Thời gian đi 2 giờ, tốc độ tối đa 80 km/h.", False),
        ("Tuyến mẫu dài 90 km, mất 2 giờ.", False),
        ("Quãng đường: 90,5 km; thời gian di chuyển: 2 giờ 15 phút.", True),
        ("Tuyến mẫu dài 90 km. Làm thủ tục mất 2 giờ.", False),
        ("Tuyến mẫu dài 90 km. Chờ phà mất 30 phút.", False),
        ("Tuyến mẫu dài 90 km. Thời lượng tham quan 2 giờ.", False),
        ("Chiều dài tuyến 90 km, thời gian di chuyển 2 giờ.", True),
        ("Chiều dài 90 km và thời gian di chuyển 2 giờ.", True),
        ("Chiều dài 90 km, thời gian di chuyển 2 giờ.", True),
        ("Tuyến mẫu dài 90 km, mất 2 giờ. Không thu phí.", True),
        ("Tuyến mẫu dài 90 km, thời gian di chuyển 2 giờ.", True),
        ("Đường hầm dài 2 km. Thời gian di chuyển cả tuyến mất 2 giờ.", False),
        ("Tuyến mẫu dài 90 km. Ăn trưa mất 30 phút.", False),
        ("Tuyến mẫu dài 90 km. Đổi vé mất 30 phút.", False),
    ):
        yield "bao xa và mất bao lâu", fact, valid

    for duration in ("mất bao lâu", "mất bao nhiêu phút"):
        for distance in ("bao xa", "bao nhiêu km"):
            # Yield the four unit combinations in the audit's column order.
            for fact, valid in (
                ("Tuyến từ Huế đến Đà Nẵng dài 90 km, mất 2 giờ.", True),
                ("Quãng đường 90 km.", False),
                ("Mất 2 giờ.", False),
                ("Tuyến từ Đà Nẵng đến Huế dài 90 km, mất 2 giờ.", False),
                ("Khởi hành lúc 7 giờ.", False),
            ):
                yield distance + " và " + duration, fact, valid

    for question, _ in _ROUTE_COMPONENTS:
        for role, fact in _ROUTE_COMPONENTS:
            yield question, fact, role == question
    for question in ("bao xa và khởi hành lúc mấy giờ", "mất bao lâu và đến nơi lúc mấy giờ",
                     "bao nhiêu km và có tuyến thay thế nào"):
        for partial in ("Quãng đường 90 km.", "Mất 2 giờ.", "Quãng đường 90 km, mất 2 giờ."):
            yield question, partial, False

    # Each compound question gets full, distance-only and second-field-only proof.
    variants = (
        ("khởi hành lúc mấy giờ", "mấy giờ xe chạy", "xe xuất phát khi nào",
         "xe rời bến lúc nào", "chuyến xe xuất bến lúc mấy giờ", "giờ xe khởi hành",
         "thời điểm xuất phát", "xe bắt đầu đi lúc mấy giờ"),
        ("đến nơi lúc mấy giờ", "khi nào tới đích", "xe sẽ đến nơi lúc mấy giờ",
         "dự kiến tới nơi lúc nào", "xe đến bến vào mấy giờ", "mấy giờ thì đến nơi"),
        ("có tuyến thay thế nào", "có đường nào khác", "có lộ trình khác không",
         "có tuyến nào thay thế", "có phương án đi đường khác không", "có đường vòng nào không"),
    )
    for second_only in (False, True):
        for phrases, (_, fact) in zip(variants, _ROUTE_COMPONENTS[2:], strict=True):
            for phrase in phrases:
                question = "bao xa và " + phrase
                if second_only:
                    yield question, fact, False
                else:
                    yield question, "Quãng đường 90 km, " + fact.lower(), True
                    yield question, "Quãng đường 90 km.", False

    for subject in ("xe ", "", "tàu ", "đoàn "):
        question = f"mấy giờ {subject}xuất phát và mấy giờ tới nơi"
        departure = (subject or "xe ").capitalize() + "xuất phát lúc 7 giờ."
        arrival = "Tới nơi lúc 9 giờ."
        yield question, departure + " " + arrival, True
        yield question, departure, False
        yield question, arrival, False


class RouteEngineRegression(unittest.TestCase):
    """Run under the data job's unittest selection, using the isolated module fixture."""

    def check_route(self, request_text, fact, valid, *, reverse=False, grade=False, pair=None):
        from qa.operational_evidence import assess_operation

        q = request_text if pair else f"Từ Huế đến Đà Nẵng {request_text}?"
        pair = pair or ("Huế", "Đà Nẵng")
        ids = {"Huế": "dst:hue", "Đà Nẵng": "dst:da-nang"}
        entities = recognize(q)["entities"]
        self.assertEqual([e["entity_id"] for e in entities], [ids[name] for name in pair])
        coords = [list(CACHED_PLACES_BY_NAME[name.casefold()][1:]) for name in pair]
        self.assertEqual(_coordinates(entities), coords)
        row = receipt(q, "ROUTE", fact, coordinates=coords[::-1] if reverse else coords)
        alleged = dict(data_status="LIVE", subjects=entities, sources=[URL],
                       operational_evidence=[row], answer=fact, knowledge_evidence=[])
        with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
            result = answer(q)
            self.assertEqual(result["intent"], "ROUTE")
            self.assertEqual(result["data_status"], "LIVE" if valid else "UNKNOWN")
            self.assertEqual(assess_operation(q, "ROUTE", alleged, WHEN) is None, valid)
            self.assertEqual(assess_operation(q, "ROUTE", result, WHEN) is None, valid)
            if valid:
                self.assertEqual(result["operational_evidence"], [row])
            else:
                self.assertFalse(result.get("operational_evidence") or result.get("sources"))
            if grade or not valid:
                verdict = evaluate_case(q, "ROUTE", result, review_time=WHEN)
                self.assertEqual(verdict["ok"], valid, verdict)

    def test_route_replay_through_answer_entrypoint(self):
        cases = list(_route_replays())
        self.assertEqual(len(cases), 144)
        for index, (question, fact, valid) in enumerate(cases, 1):
            with self.subTest(index=index, question=question, fact=fact):
                self.check_route(question, fact, valid, reverse=index == 6, grade=19 <= index <= 38)

    def test_place_mentions_between_action_and_question(self):
        from answer_focus import route_request_fields
        from unittest.mock import patch

        start, end = "Xe xuất phát lúc 7 giờ.", "Tới nơi lúc 9 giờ."
        for pair in (("Huế", "Đà Nẵng"), ("Đà Nẵng", "Huế")):
            a, b = pair
            for q in (
                f"Từ {a} đến {b} xe xuất phát lúc mấy giờ và đến nơi lúc mấy giờ?",
                f"Xe xuất phát từ {a} lúc mấy giờ và đến nơi lúc mấy giờ tại {b}?",
                f"Xe ở {a} xuất phát lúc mấy giờ và đến {b} lúc mấy giờ?",
                f"Xe xuất phát từ {a} lúc mấy giờ và đến {b} lúc mấy giờ?",
                f"Mấy giờ xe xuất phát từ {a} và mấy giờ tới {b}?",
                f"Mấy giờ xe xuất phát từ {a} và tới {b} lúc mấy giờ?",
                f"Xe rời bến ở {a} lúc mấy giờ và mấy giờ tới {b}?",
                f"Xe khởi hành ở {a} lúc mấy giờ và tới {b} lúc mấy giờ?",
            ):
                for fact, valid in ((start + " " + end, True), (start, False), (end, False)):
                    with self.subTest(q=q, fact=fact):
                        self.assertEqual(route_request_fields(q), {"departure", "arrival"})
                        self.check_route(q, fact, valid, pair=pair)
                with self.subTest(q=q, fact=None), patch("conversation_engine.OPEN_API_ADAPTER.route") as route:
                    result = answer(q)
                    route.assert_not_called()
                    self.assertEqual(result["data_status"], "UNKNOWN")
                    self.assertEqual(result["answer_scope_gaps"], ["giờ khởi hành", "giờ đến nơi"])
            for q, fact, field in (
                (f"Từ {a} đến {b} mấy giờ xe xuất phát?", start, "departure"),
                (f"Xe từ {a} tới {b} lúc mấy giờ?", end, "arrival"),
                (f"Xe khởi hành từ {a} lúc 7 giờ và đến {b} lúc mấy giờ?", end, "arrival"),
                (f"Xe xuất phát từ {a} lúc mấy giờ và tới {b} lúc 9 giờ?", start, "departure"),
            ):
                with self.subTest(q=q, fact=fact):
                    self.assertEqual(route_request_fields(q), {field})
                    self.check_route(q, fact, True, pair=pair)

    def test_single_quantity_and_context(self):
        for question, fact, valid in (
            ("bao nhiêu km", "Quãng đường 90 km.", True),
            ("mất bao nhiêu phút", "Mất 2 giờ.", True),
            ("mất mấy tiếng", "Thời gian di chuyển 2 giờ.", True),
            ("bao nhiêu ki-lô-mét", "Chiều dài tuyến 90 km.", True),
            ("bao xa và khởi hành lúc mấy giờ", "Quãng đường 90 km, khởi hành lúc 7 giờ.", True),
            ("mất bao lâu và đến nơi lúc mấy giờ", "Mất 2 giờ, đến nơi lúc 9 giờ.", True),
            ("bao nhiêu km và có tuyến thay thế nào", "Quãng đường 90 km. Có tuyến thay thế qua điểm trung chuyển.", True),
            ("mấy giờ xe xuất phát và mấy giờ tới nơi", "Xe xuất phát lúc 7 giờ. Tới nơi lúc 9 giờ.", True),
            ("khi nào đến bến", "Xuất phát lúc 7 giờ.", False),
            ("có đường đi khác nào", "Đường đi khác qua bến trung chuyển.", True),
            ("giờ xe khởi hành là 7 giờ, quãng đường dài bao xa", "Quãng đường 90 km.", True),
            ("bao xa nếu giờ xuất phát là 07:30", "Quãng đường 90 km.", True),
            ("bao xa nếu giờ dự kiến tới bến 09h30", "Quãng đường 90 km.", True),
            ("xuất bến lúc 7 giờ và đi mất bao lâu", "Mất 2 giờ.", True),
            ("bao xa và khởi hành lúc 7 giờ thì mấy giờ đến nơi", "Quãng đường 90 km, đến nơi lúc 9 giờ.", True),
            ("bao xa và mấy giờ xe sẽ tới nơi", "Quãng đường 90 km.", False),
            ("bao xa và xe chạy từ mấy giờ", "Quãng đường 90 km.", False),
            ("bao xa và mấy giờ xe bắt đầu chạy", "Quãng đường 90 km.", False),
        ):
            with self.subTest(question=question, fact=fact):
                self.check_route(question, fact, valid)

    def test_vehicle_is_context_not_the_requested_information(self):
        for request, fact in (
            ("mấy giờ xe xuất bến", "Chuyến xe xuất bến lúc 7 giờ."),
            ("xe bắt đầu đi lúc mấy giờ", "Xe bắt đầu đi lúc 7 giờ."),
            ("khi nào tàu tới nơi", "Tàu tới nơi lúc 9 giờ."),
            ("có đường nào khác", "Có đường vòng qua điểm trung chuyển."),
            ("có đường vòng nào không", "Có đường vòng qua điểm trung chuyển."),
            ("đi xe mất mấy tiếng", "Mất 2 giờ."),
        ):
            with self.subTest(request=request):
                self.check_route(request, fact, True)
        engine = ConversationIntelligenceEngine()
        q = "Từ Huế đến Đà Nẵng mấy giờ xe xuất phát và mấy giờ tới nơi?"
        intents = engine.detect_intents(q)
        self.assertIn("TRANSPORT", intents)
        self.assertIn("ROUTE", intents)
        self.assertEqual(engine._primary_intent(q, intents), "ROUTE")
        for q in ("Ở Huế có những loại xe nào?", "Từ Huế đến Đà Nẵng có những loại xe nào?"):
            with self.subTest(q=q):
                self.assertEqual(engine._primary_intent(q, engine.detect_intents(q)), "TRANSPORT")

    def test_two_endpoint_catalog_questions_retain_direction_and_requested_fields(self):
        from answer_focus import route_request_fields
        from selfqa_catalog import catalog

        engine = ConversationIntelligenceEngine()
        queries = [q for q in catalog() if q.startswith(("Từ trung tâm ", "Nếu tuyến từ "))]
        self.assertEqual(len(queries), 16)
        for q in queries:
            with self.subTest(question=q):
                places = engine._local_geographic_places(q)
                self.assertEqual(len(places), 2)
                self.assertLess(q.index(places[0]["name"]), q.index(places[1]["name"]))
                self.assertEqual(engine._primary_intent(q, engine.detect_intents(q)), "ROUTE")
                expected = {"alternative"} if q.startswith("Nếu") else {"distance", "duration"}
                self.assertEqual(route_request_fields(q), expected)

    def test_no_road_lookup_to_answer_clock_only_question_without_schedule(self):
        from unittest.mock import patch

        with patch("conversation_engine.OPEN_API_ADAPTER.route", return_value={}) as route:
            result = answer("Từ Huế đến Đà Nẵng mấy giờ xe xuất phát và mấy giờ tới nơi?")
            route.assert_not_called()
        self.assertEqual(result["intent"], "ROUTE")
        self.assertEqual(result["data_status"], "UNKNOWN")
        self.assertEqual(result["answer_scope_gaps"], ["giờ khởi hành", "giờ đến nơi"])
        self.assertIn("Huế", result["answer"])
        self.assertIn("Đà Nẵng", result["answer"])
        self.assertNotIn(" km", result["answer"])

    def test_road_metrics_cannot_supply_schedule(self):
        from conversation_engine import _route_schedule_gap

        original = dict(data_status="LIVE", answer="Tuyến thử dài 90 km.", sources=[URL])
        result = _route_schedule_gap(original, {"distance", "departure"})
        self.assertEqual(result["data_status"], "PARTIAL")
        self.assertTrue(result["scope_incomplete"])
        self.assertIn("90 km", result["answer"])
        self.assertIn("giờ khởi hành", result["answer"])
        self.assertNotIn("giờ đến nơi", result["answer"])
        self.assertEqual(result["sources"], [URL])
        self.assertEqual(_route_schedule_gap(original, {"distance"}), original)
