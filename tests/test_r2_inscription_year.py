"""Exact inscription data and contradictory claims on both stopped read paths."""
import pytest

from self_qa_loop import UNESCO_INSCRIPTION_CASES
from selfqa_feedback_loop import offline
from test_retrieval_scope_provenance import answer_with_fixture, claim


CASES = (
    ("unesco-948", "rec:a88e364283ff0feb5bd6"),
    ("unesco-678", "dst:hue"),
    ("unesco-949", "dst:my-son"),
)


def inscription_row(case, entity):
    name, year, url, question = UNESCO_INSCRIPTION_CASES[case]
    row = claim(f"whc:{case}:inscription", entity, name, "topic:16/inscription", "HERITAGE_INSCRIPTION",
                f"{name} được UNESCO ghi danh vào Danh sách Di sản thế giới năm {year}.", url)
    return question, {**row, "heritage_subject": name}, str(year)


@pytest.mark.parametrize("case,entity", CASES)
def test_both_inscription_paths_require_a_scoped_credible_year(answer_with_fixture, case, entity):
    question, row, year = inscription_row(case, entity)
    positive_url, = row["sources"]
    alternate = {**row, "knowledge_id": "qa:alternate-inscription", "revision": 20,
                 "value": row["value"].replace(year, "2001" if year != "2001" else "2002")}
    missing = {**row, "value": f"{row['entity']} được UNESCO ghi danh vào Danh sách Di sản thế giới."}
    with offline():
        for stopped in (True, False):
            accepted = answer_with_fixture(question, [row], stopped=stopped)
            assert accepted["data_status"] == "VERIFIED" and accepted["answer"] == row["value"]
            evidence, = accepted["knowledge_evidence"]
            assert evidence["source_urls"] == [positive_url]
            assert evidence["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": row["revision"]}]
            for incorrect in (
                    [row, alternate], [alternate, row], [missing], [alternate],
                    [{**row, "value": row["value"].replace(year, "2999")}],
                    [{**row, "value": row["value"].replace(year, "1500")}],
                    [{**row, "value": row["value"].replace(year, f"{year} hoặc 2001")}],
                    [{**row, "value": f"{row['entity']} được xây dựng năm {year}."}],
                    [{**row, "value": row["value"].replace("được UNESCO", "chưa được UNESCO")}],
                    [{**row, "knowledge_id": "qa:id-only-no-official-whc"}],
                    [{**row, "topic_id": "topic:16"}],
                    [{**row, "provenance": []}],
                    [{**row, "status": "REVOKED"}],
                    [{**row, "publication_authorized": False}],
            ):
                result = answer_with_fixture(question, incorrect, stopped=stopped)
                assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
            for other in (
                    {**alternate, "status": "REVOKED"}, {**alternate, "status": "PENDING_REVIEW"},
                    {**alternate, "publication_authorized": False}, {**alternate, "topic_id": "topic:16"},
                    {**alternate, "value": row["value"]},
            ):
                result = answer_with_fixture(question, [other, row], stopped=stopped)
                assert result["answer"] == row["value"]
            construction = answer_with_fixture(
                f"{row['entity']} được xây dựng năm nào?", [row], stopped=stopped,
            )
            assert construction["data_status"] == "UNKNOWN" and not construction["knowledge_evidence"]


def test_inscription_year_rule_works_without_registered_reference_case(answer_with_fixture):
    url = "https://whc.unesco.org/en/list/1358"
    entity = "rec:13a136a0b4f20e3604ed"
    name = "Thành nhà Hồ"
    row = claim("whc:unesco-1358:inscription", entity, name, "topic:16/inscription", "HERITAGE_INSCRIPTION",
                f"{name} được xây dựng năm 1397. UNESCO ghi danh {name} năm 2011.", url)
    row["heritage_subject"] = name
    query = "Thành nhà Hồ ở Thanh Hóa được UNESCO ghi danh vào năm nào?"
    alternate = {**row, "knowledge_id": "qa:alternate", "value": row["value"].replace("2011", "2020")}
    with offline():
        for stopped in (True, False):
            result = answer_with_fixture(query, [row], stopped=stopped)
            assert result["data_status"] == "VERIFIED" and result["answer"] == f"UNESCO ghi danh {name} năm 2011."
            for rows in ([alternate, row], [row, alternate]):
                result = answer_with_fixture(query, rows, stopped=stopped)
                assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
