"""Review a short route as a proposal before falling back to location lookups."""
from datetime import date, datetime
from unittest import TestCase
from unittest.mock import patch

import pytest
from tests.test_journey_issue59 import journey_client

from journey_engine import JourneyIntelligenceEngine
from journey_operations import explicit_tour_request, proposal_schedule_text, resolve_departure, supplied_tour
from intelligence_orchestrator import request_route

QUESTION = "Hãy cho tôi phân tích về tour Đà Nẵng - Hội An - Huế 3 ngày khởi hành từ ngày mai"
STOPS = ["Đà Nẵng", "Hội An", "Huế"]
DATES = ["2026-12-31", "2027-01-01", "2027-01-02"]


class CompactDepartureTests(TestCase):
    def test_compact_review_and_route_parser_agree(self):
        calls = []
        engine = JourneyIntelligenceEngine(geocoder=lambda name: calls.append(name))
        for message in (
            QUESTION,
            "Tour Đà Nẵng - Hội An - Huế 3 ngày khởi hành: 31/12/2026",
            "Tour Đà Nẵng - Hội An - Huế 3 ngày khởi hành：ngày mai",
            "Đánh giá tour Đà Nẵng - Hội An - Huế 3 ngày khởi hành: từ ngày mai",
            "Đánh giá tour Đà Nẵng - Hội An - Huế 3 ngày bắt đầu: 2026-12-31",
            "Tôi muốn phân tích tour Đà Nẵng - Hội An - Huế 3 ngày khởi hành từ ngày mai ạ",
            "Phân tích giúp tôi hành trình Đà Nẵng → Hội An → Huế 3N2Đ, xuất phát ngày mai",
            "Đà Nẵng - Hội An - Huế 3 ngày khởi hành từ ngày mai",
            "Hãy phân tích lịch trình 3 ngày Đà Nẵng, Hội An, Huế khởi hành vào ngày 31/12/2026",
            "Đánh giá tour Đà Nẵng – Hội An – Huế 3 ngày 2 đêm bắt đầu 2026-12-31",
            "Tour Đà Nẵng - Hội An - Huế 3 ngày, khởi hành ngày mai nhé!",
        ):
            assert explicit_tour_request(message) and not supplied_tour(message), message
            assert request_route("ITINERARY", [], query=message)["creates_itinerary"]
            assert resolve_departure(message, date(2026, 12, 30)) == DATES[0]
            days = engine.parse_days(message)
            assert [d["text"] for d in days] == STOPS, (message,days)
            assert all(d["day_assignment"] == "PROPOSAL" for d in days)
            for day in days:
                stop, = day["stops"]
                assert stop["input_label"] == day["text"]
                assert stop["name"] in message[stop["position"]:stop["position_end"]]
        assert not calls
        assert resolve_departure(QUESTION.replace("ngày mai", "31/02/2027")) is None


    def test_compact_review_does_not_steal_lookups_or_existing_tour(self):
        for q in (
            "Xem ảnh Đà Nẵng - Hội An 3 ngày khởi hành từ ngày mai", "Bản tin mưa Đà Nẵng - Huế 3 ngày khởi hành ngày mai",
            "Thời tiết Đà Nẵng - Huế 3 ngày", "So sánh Đà Nẵng - Huế 3 ngày", "Khoảng cách Đà Nẵng - Huế 3 ngày",
            "Vé xe Đà Nẵng - Huế 3 ngày", "Tham khảo giá Đà Nẵng - Hội An 3 ngày?", "Lịch sử Đà Nẵng, Hội An 3 ngày?",
            "Hãy phân tích hành trình này Đà Nẵng - Hội An 3 ngày", "Tour cũ Đà Nẵng - Hội An 3 ngày",
            "Hãy phân tích tour này 3 ngày khởi hành ngày mai", "Nếu tour này khởi hành ngày mai thì sao?",
            "Huế - Đà Nẵng 3 ngày mưa thì sao?", "Đà Nẵng - Hội An 0 ngày khởi hành từ ngày mai",
        ):
            assert not explicit_tour_request(q), q
            assert not request_route("ITINERARY", [], query=q)["creates_itinerary"], q


    def test_missing_route_and_weather_preserve_proposal_and_no_false_clearance(self):
        engine = JourneyIntelligenceEngine(weather_provider=lambda place: [], geocoder=lambda name: None)
        with patch("journey_engine.engine.OPEN_API_ADAPTER.route", side_effect=[None, TimeoutError()]):
            result = engine.analyze("Tour", QUESTION, start_date=DATES[0])
        text = proposal_schedule_text(result)
        assert [row["places"] for row in result["days"]] == [[s] for s in STOPS]
        assert all(row["forecast_status"] == "UNKNOWN" for row in result["weather_impact"])
        assert len(result["plan_b"]) == 3
        assert text.count("Chưa có dự báo đúng ngày") == 3
        for when in DATES:
            assert date.fromisoformat(when).strftime("%d/%m/%Y") in text
        result["weather_impact"][0].update(forecast_dates=[DATES[1]], action="Wrong day")
        result["weather_impact"][1].update(forecast_dates=[DATES[1]], action="Right day")
        result["weather_impact"][2].update(official_alerts=[{"id":"fixture"}], action="Official warning")
        text = proposal_schedule_text(result)
        assert "Wrong day" not in text and "Right day" in text and "Official warning" in text


# This runs through the same authenticated, network-isolated Flask client
# as the saved journey regressions. The data CI selects TestCase methods.
class AuthenticatedDepartureTests(TestCase):
    @pytest.fixture(autouse=True)
    def bind_client(self, journey_client, monkeypatch):
        self.client_pair = journey_client
        self.patch = monkeypatch

    def test_review_from_authenticated_chat_rolls_into_new_year(self):
        class Dec30(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 30, 9, 15, tzinfo=tz)

        self.patch.setattr("journey_operations.datetime", Dec30)
        send, _ = self.client_pair
        result = send(QUESTION)
        assert result["intent"] == "ITINERARY"
        assert result["journey_status"] == "PREPARED"
        assert result["itinerary"] == QUESTION
        assert result["start_date"] == DATES[0]
        assert [d["visit_date"] for d in result["days"]] == DATES
        assert [row["input_label"] for row in result["route_stops"]] == STOPS
        assert [row["places"] for row in result["days"]] == [[s] for s in STOPS]
        assert len(result["plan_b"]) == 3
        assert "Chưa có thông tin chi tiết" not in result["answer"]
        assert "Đà Nẵng → Hội An → Huế" in result["answer"]
        assert "02/01/2027" in result["answer"]
