import pytest

from knowledge_recognition import normalize, recognize
from selfqa_feedback_loop import offline
from test_retrieval_scope_provenance import answer_with_fixture
from test_reviewed_answer_scopes import claim


PROVINCE = "adm:51"
DESTINATION = "rec:447e8be38c9a259a1644"
TOPICS = [("topic:18", "CULTURE"), ("topic:18/customs", "CULTURE"), ("topic:25", "CRAFT")]


def _scope_rows(entity_id, name, label):
    return [dict(claim(f"qa:scope-{label}-{index}", entity_id, name, topic, domain,
                       f"Nội dung tổng hợp {label} {index}.", f"https://example.invalid/{label}/{index}"),
                 revision=index + 2) for index, (topic, domain) in enumerate(TOPICS)]


@pytest.mark.parametrize(("mention", "expected_id"), [
    pytest.param("Quảng Ngãi", DESTINATION, id="L0"),
    pytest.param("tỉnh Quảng Ngãi", PROVINCE, id="L1"),
    pytest.param("điểm đến Quảng Ngãi", DESTINATION, id="L2"),
    pytest.param("Quảng Ngãi, chỉ xét phạm vi cấp tỉnh", PROVINCE, id="L3"),
    pytest.param("Quảng Ngãi (phạm vi toàn tỉnh)", PROVINCE, id="L4"),
    pytest.param("Quảng Ngãi (cấp tỉnh)", PROVINCE, id="L5"),
])
@pytest.mark.parametrize("stopped", [False, True], ids=["general", "review"])
def test_provincial_culture_scope_stays_exact_at_each_public_ledger_layout(
        answer_with_fixture, mention, expected_id, stopped):
    question = f"Giá trị văn hóa, phong tục và nghề truyền thống tại {mention} là gì?"
    canonical = "Giá trị văn hóa, phong tục và nghề truyền thống tại tỉnh Quảng Ngãi là gì?"
    provincial = _scope_rows(PROVINCE, "Tỉnh Quảng Ngãi", "province")
    local = _scope_rows(DESTINATION, "Quảng Ngãi", "destination")
    with offline():
        for local_count, destination_status in ((0, "REFERENCE"), (1, "PARTIAL"), (3, "VERIFIED")):
            rows = provincial + local[:local_count]
            result = answer_with_fixture(question, rows, stopped=stopped)
            assert result["intent"] == "CULTURE"
            assert [row["entity_id"] for row in result["subjects"]] == [expected_id]
            assert {row["entity_id"] for row in result["cognition"]["coverage"]} == {expected_id}
            assert {row["topic_id"] for row in result["cognition"]["coverage"]} == {topic for topic, _ in TOPICS}
            evidence = result["knowledge_evidence"]
            if expected_id == PROVINCE:
                assert result["data_status"] == "VERIFIED"
                assert result.get("scope_resolution") is None
                assert {item["entity_id"] for item in evidence} == {PROVINCE}
                sources = {url for row in provincial for url in row["sources"]}
                revisions = {row["knowledge_id"]: row["revision"] for row in provincial}
                assert {url for item in evidence for url in item["source_urls"]} == sources
                assert {ref["knowledge_id"]: ref["revision"] for item in evidence for ref in item["claim_revisions"]} == revisions
                expected = answer_with_fixture(canonical, list(reversed(rows)), stopped=stopped)
                assert (result["answer"], evidence) == (expected["answer"], expected["knowledge_evidence"])
            else:
                assert result["data_status"] == destination_status
                assert sum(item["entity_id"] == DESTINATION for item in evidence) == local_count
                assert all(item.get("regional_context_only") for item in evidence if item["entity_id"] == PROVINCE)
        if expected_id == PROVINCE:
            result = answer_with_fixture(question, local, stopped=stopped)
            assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
            assert [row["entity_id"] for row in result["subjects"]] == [PROVINCE]


@pytest.mark.parametrize(("question", "ids", "qualified_mention"), [
    ("Quang Ngai (pham vi toan tinh) co phong tuc gi?", [PROVINCE], "quang ngai pham vi toan tinh"),
    ("Sơn La (cấp tỉnh) có phong tục gì?", ["adm:14"], "sơn la cấp tỉnh"),
    ("Các văn bản cấp tỉnh về điểm đến Quảng Ngãi gồm những gì?", [DESTINATION], "quảng ngãi"),
    ("Quảng Ngãi hay tỉnh Quảng Ngãi?", [DESTINATION, PROVINCE], "quảng ngãi"),
    ("So sánh Quảng Ngãi (cấp tỉnh) với điểm đến Quảng Ngãi?", [PROVINCE, DESTINATION], "quảng ngãi cấp tỉnh"),
    ("Văn hóa tại Quảng Ngãi và Lào Cai (cấp tỉnh) là gì?", [DESTINATION, "adm:15"], "lào cai cấp tỉnh"),
    ("Cầu ngói Thanh Toàn (cấp tỉnh) có gì?", ["poi:thanh-toan-covered-bridge"], "cầu ngói thanh toàn"),
    ("Giá trị văn hóa ở Sơn La, xét trên phạm vi toàn tỉnh là gì?", ["adm:14"], "sơn la xét trên phạm vi toàn tỉnh"),
    ("Phạm vi phong tục Cao Bằng (ở cấp tỉnh) là gì?", ["adm:04"], "cao bằng ở cấp tỉnh"),
    ("Phong tục nơi điểm đến Quảng Ngãi (chỉ xét cấp tỉnh) là gì?", [DESTINATION], "quảng ngãi"),
    ("Phong tục Quảng Ngãi, chỉ xét ở cấp tỉnh là gì?", [PROVINCE], "quảng ngãi chỉ xét ở cấp tỉnh"),
])
def test_province_suffix_binds_only_to_the_adjacent_same_name_destination(question, ids, qualified_mention):
    result = recognize(question)
    assert [entity["entity_id"] for entity in result["entities"]] == ids
    words = normalize(question).split()
    assert qualified_mention in [" ".join(words[span["start"]:span["end"]]) for span in result["mention_spans"]]
