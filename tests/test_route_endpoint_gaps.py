"""Clarify the missing location without claiming a road closure or guessing coordinates."""
from unittest.mock import patch

import pytest

from conversation_engine import ConversationIntelligenceEngine, OPEN_API_ADAPTER


@pytest.mark.parametrize("first,second,detail", [
    ((None, None), (16.0, 108.2), "chưa xác định được tọa độ điểm đi (A)"),
    ((16.0, 108.2), (None, None), "chưa xác định được tọa độ điểm đến (B)"),
    ((None, 108.2), (float("nan"), 107.8), "điểm đi (A) và điểm đến (B)"),
    ((16.0, 108.2), (16.0, 108.2), "hai đầu tuyến đang trùng tọa độ"),
])
def test_unavailable_endpoint_prompts_for_exact_landmark(first, second, detail):
    engine = ConversationIntelligenceEngine()
    with patch.object(engine, "_coordinates_for_place", side_effect=[first, second]), \
            patch.object(OPEN_API_ADAPTER, "route") as request:
        result = engine._alternative_route_answer(
            "Từ A đến B có tuyến thay thế nào?", ["ROUTE"], [{"name": "A"}, {"name": "B"}])
        request.assert_not_called()
    assert detail.casefold() in result["answer"].casefold()
    assert "mốc đón, trả cụ thể" in result["answer"]
    assert result["route_diagnostics"]["state"] == "ENDPOINT_COORDINATES_UNAVAILABLE"
    assert result["data_status"] == "UNKNOWN"
    assert result["answer_scope_gaps"] and not result["route_alternatives"]
