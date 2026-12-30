"""Independent field and lineage witnesses for historical and broad lookups."""
import pytest

from knowledge_recognition import normalize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim, heritage


@pytest.fixture(autouse=True)
def local_only():
    with offline():
        yield


def record(key, text, *, dynasty=False, topic=None):
    entity, name, facet = (("dynasty:nha-nguyen", "Nhà Nguyễn", "topic:11") if dynasty
                           else ("dst:hue", "Huế", "topic:16"))
    return claim("scope:" + key, entity, name, topic or facet, "HISTORY", text,
                 "https://example.invalid/" + key)


def assert_lineage(result, *records):
    assert len(result["knowledge_evidence"]) == len(records)
    for row in records:
        item, = [e for e in result["knowledge_evidence"] if row["knowledge_id"] in e["claim_ids"]]
        assert item["entity_id"] == row["entity_id"]
        assert item["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": row["revision"]}]
        assert item["source_urls"] == row["sources"]


@pytest.mark.parametrize("question", [
    "Bạn có thể kể cho em vài nét về Huế nhé?",
    "Tom tat doi net chinh ve Hue cho khach voi",
    "Huế có nét gì đáng chú ý vậy ạ?",
    "Mình muốn biết tổng quan về Huế",
])
def test_spoken_overview_preserves_source(answer_frozen, question):
    row = record("summary", "Huế có cảnh quan mẫu.", topic="overview")
    answer = answer_frozen(question, [row])
    assert row["value"] in answer["answer"]
    assert_lineage(answer, row)


@pytest.mark.parametrize("question", [
    "Kể cho tôi vài nét về xóm chài Bến Mẫu ở Huế nhé",
    "Tom tat ve nghe det o Hue cho toi voi",
    "Cầu Mẫu ở Huế có gì đặc biệt vậy?",
    "Huế có gì nổi bật về nghề trồng dâu?",
])
def test_parent_is_not_a_specific_subject(answer_frozen, question):
    row = record("summary", "Nội dung chung không liên quan.", topic="overview")
    answer = answer_frozen(question, [row])
    assert answer["data_status"] != "VERIFIED"
    assert not answer["knowledge_evidence"] and row["value"] not in answer["answer"]


@pytest.mark.parametrize("plain", [False, True])
def test_inscription_and_national_rank_use_different_evidence(answer_frozen, plain):
    question = "Năm nào Cố đô Huế được công nhận ở cấp quốc gia đặc biệt và UNESCO ghi danh năm nào?"
    single = "Cố đô Huế được UNESCO công nhận là di sản thế giới vào năm nào?"
    if plain:
        question, single = (normalize(q, fold=True) for q in (question, single))
    world = heritage("678", "dst:hue", "Huế", "Quần thể di tích Cố đô Huế", 2001)
    domestic = record("rank", "Cố đô Huế được xếp hạng di tích quốc gia đặc biệt năm 2003.")
    assert_lineage(answer_frozen(single, [world]), world)
    for rows in ([world, domestic], [domestic, world]):
        result = answer_frozen(question, rows)
        assert result["data_status"] == "VERIFIED"
        assert_lineage(result, world, domestic)
    for row, other, missing in ((world, domestic, "xếp hạng"), (domestic, world, "UNESCO")):
        result = answer_frozen(question, [row, other | {"publication_authorized": False}])
        assert result["data_status"] == "PARTIAL"
        assert missing in " ".join(result["answer_scope_gaps"])
        assert_lineage(result, row)
    alternate = record("other", domestic["value"].replace("2003", "2005"))
    for rows in ([domestic, alternate], [alternate, domestic]):
        result = answer_frozen(question, [world, *rows])
        assert result["data_status"] == "PARTIAL"
        assert_lineage(result, world)


def test_decision_number_and_rank_year_are_not_interchangeable(answer_frozen):
    question = "Cố đô Huế được xếp hạng di tích quốc gia đặc biệt theo quyết định nào?"
    year = record("year", "Cố đô Huế được xếp hạng di tích quốc gia đặc biệt năm 2001.")
    decision = record("decision", "Cố đô Huế được xếp hạng di tích quốc gia đặc biệt theo Quyết định số 77/QĐ.")
    assert_lineage(answer_frozen(question, [year, decision]), decision)
    assert not answer_frozen(question, [year])["knowledge_evidence"]


def test_artefact_needs_its_own_chronology_and_recognition(answer_frozen):
    question = "Ấn đồng triều Nguyễn có niên đại nào và được công nhận là bảo vật quốc gia khi nào?"
    chronology = record("chronology", "Triều Nguyễn tồn tại từ 1801 đến 1891.", dynasty=True)
    dating = record("dating", "Ấn đồng triều Nguyễn có niên đại từ 1801 đến 1891.", dynasty=True)
    designation = record("designation", "Ấn đồng triều Nguyễn được công nhận là bảo vật quốc gia năm 2004.", dynasty=True)
    assert not answer_frozen(question, [chronology])["knowledge_evidence"]
    partial = answer_frozen(question, [chronology, dating])
    assert partial["data_status"] == "PARTIAL"
    assert_lineage(partial, dating)
    complete = answer_frozen(question, [chronology, designation, dating])
    assert complete["data_status"] == "VERIFIED"
    assert_lineage(complete, dating, designation)
    precise = "Ấn đồng triều Nguyễn có từ năm nào?"
    assert not answer_frozen(precise, [dating, designation, chronology])["knowledge_evidence"]
    finished = record("finished", "Ấn đồng triều Nguyễn được đúc xong năm 1809.", dynasty=True)
    completion = "Chiếc ấn đồng triều Nguyễn được đúc xong vào năm nào?"
    assert_lineage(answer_frozen(completion, [dating, designation, finished]), finished)


def test_duration_is_calculated_from_the_reviewed_span_only(answer_frozen):
    question = "Trieu Nguyen ton tai bao nhieu nam?"
    span = record("span", "Triều Nguyễn tồn tại từ năm 1808 đến năm 1894.", dynasty=True)
    result = answer_frozen(question, [span])
    assert "86 năm" in result["answer"]
    assert_lineage(result, span)
    assert result["knowledge_evidence"][0]["fact"] == span["value"]


@pytest.mark.parametrize("question", [
    "Trieu Nguyen ton tai tu nam nao den nam nao?",
    "Nhà Nguyễn tồn tại bao nhiêu năm?",
    "Triều Nguyễn đóng đô ở đâu?",
])
def test_approved_dynasty_period_in_parentheses(answer_frozen, question):
    text = "Nhà Nguyễn là một triều đại (1803–1902), đặt kinh đô tại Thành Mẫu."
    span = record("reviewed", text, dynasty=True)
    del span["publication_authorized"]
    span.update(verification_method="MANUAL_AUTHORITATIVE_SOURCE_REVIEW",
                evidence_grade="AUTHORITATIVE_SOURCE_SCOPED")
    result = answer_frozen(question, [span])
    assert result["data_status"] == "VERIFIED"
    assert_lineage(result, span)
    if "bao nhiêu" in question:
        assert "99 năm" in result["answer"]
    for invalid in ({"publication_authorized": False}, {"publication_status": "REVIEW_REQUIRED"},
                    {"verification_method": None}, {"status": "REVOKED"}, {"review_only": True},
                    {"source_read_authorized": False}, {"evidence_grade": ""}):
        assert not answer_frozen(question, [span | invalid])["knowledge_evidence"]


@pytest.mark.parametrize("text", [
    "Nhà Nguyễn có một vị vua (1803–1902) trị vì tại đây.",
    "Triều Nguyễn là triều đại (1902–1803).",
    "Nhà Nguyễn là một triều đại (1803–1902) hoặc (1805–1907).",
    "Nhà Nguyễn có một hiện vật. Triều khác tồn tại từ năm 1803 đến năm 1902.",
])
def test_ambiguous_or_unrelated_lifetime_is_not_dynasty_chronology(answer_frozen, text):
    result = answer_frozen("Nhà Nguyễn tồn tại bao nhiêu năm?", [record("bad", text, dynasty=True)])
    assert not result["knowledge_evidence"]
