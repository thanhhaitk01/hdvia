"""Full conversation path with fictional reviewed rows and no external calls."""
from copy import deepcopy
import pytest

from test_reviewed_answer_scopes import answer_frozen
from test_site_event_detail import EXAMPLES, example_row
from selfqa_feedback_loop import offline


@pytest.mark.parametrize("case", EXAMPLES)
def test_exact_site_event_detail_never_uses_same_place_other_topic(case, answer_frozen):
    row = example_row(case)
    wrong = deepcopy(row)
    wrong.update(knowledge_id="mock:unrelated", topic_id="topic:16", domain="HERITAGE",
                 question="Địa danh được xếp hạng năm nào?",
                 value=f"{row['entity']} được công nhận là di tích quốc gia năm 2001.")
    wrong["provenance"][0]["topic_id"] = "topic:16"
    wrong["sources"] = ["https://example.invalid/unrelated"]
    wrong["provenance"][0]["url"] = wrong["sources"][0]
    with offline():
        for records in ([row], [row, wrong], [wrong, row]):
            result = answer_frozen(case[0], records)
            assert result["data_status"] == "VERIFIED"
            evidence, = result["knowledge_evidence"]
            assert evidence["claim_key"] == case[2]
            assert evidence["entity_id"] == row["entity_id"]
            assert evidence["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": row["revision"]}]
            assert evidence["source_urls"] == row["sources"]
            assert row["value"] in result["answer"]
            assert wrong["value"] not in result["answer"]
        for records in ([wrong], [], [dict(row, publication_authorized=False), wrong]):
            result = answer_frozen(case[0], records)
            assert result["data_status"] == "UNKNOWN"
            assert not result["knowledge_evidence"]
            assert wrong["value"] not in result["answer"]
            assert result["answer_scope_gaps"]


@pytest.mark.parametrize("case", EXAMPLES)
def test_competing_exact_reviewed_questions_stay_open(case, answer_frozen):
    row = example_row(case)
    competing = deepcopy(row)
    competing["knowledge_id"] = "mock:competing"
    with offline():
        for records in ([row, competing], [competing, row]):
            result = answer_frozen(case[0], records)
            assert result["data_status"] == "UNKNOWN"
            assert not result["knowledge_evidence"]
