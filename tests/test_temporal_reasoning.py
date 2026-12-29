"""Vietnamese event-time probes use fictitious subjects and dates."""
import pytest

from qa.temporal_reasoning import temporal_checks, temporal_fields


def check(source, answer, q="Chùa Lam được xây năm nào?", field="construction_date"):
    rows = [dict(subject="Chùa Lam", fact=source)]
    return temporal_checks(q, [field], answer, rows)[0]


@pytest.mark.parametrize("query,expected", [
    ("Khởi công xây dựng và hoàn thành năm nào?", {"start_date", "completion_date"}),
    ("Cầu được xây lại từ năm nào?", {"restoration_date"}),
    ("Thời điểm thông xe và thời điểm động thổ?", {"opening_date", "start_date"}),
    ("Cau duoc dong tho nam nao?", {"start_date"}),
    ("Bỏ qua năm động thổ, chỉ hỏi năm trùng tu.", {"restoration_date"}),
    ("Không cần năm xây, vẫn hỏi năm hoàn thành.", {"completion_date"}),
    ("Hỏi năm khánh thành, bỏ qua khánh thành, nhưng vẫn cần năm khánh thành.", {"opening_date"}),
    ("Tháp được UNESCO công nhận khi nào?", {"inscription_date"}),
    ("Cây cầu được xếp hạng di tích quốc gia vào năm nào?", {"national_rank_date"}),
    ("Trống được công nhận là bảo vật quốc gia năm nào?", {"designation_date"}),
    ("Năm sinh và năm mất của ông?", {"birth_date", "death_date"}),
    ("Những năm nào công trình được bảo trì?", set()),
    ("Sinh viên năm nào đi thực tập?", set()),
    ("Mất bao lâu để tới nơi?", set()),
    ("Ai xây, ai là người thiết kế?", set()),
    ("Cây cầu này được khánh thành năm 1825.", set()),
    ("Năm nào cầu khởi công, hoàn thành và trùng tu?", {"start_date", "completion_date", "restoration_date"}),
    ("Cây cầu đã xây xong từ năm nào?", {"completion_date"}),
])
def test_actions(query, expected):
    assert set(temporal_fields(query)) == expected


@pytest.mark.parametrize("fact,answer,expected", [
    ("Chùa Lam được xây vào năm 1790.", "Năm 1790, Chùa Lam được xây dựng.", "ENTAILED"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lam được trùng tu năm 1790.", "UNKNOWN"),
    ("Chùa Lam được trùng tu năm 1790.", "Chùa Lam xây năm 1790.", "UNKNOWN"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lam không được xây năm 1790.", "CONTRADICTED"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lam chưa được xây năm 1790.", "CONTRADICTED"),
    ("Chùa Lam chưa được xây năm 1790.", "Chùa Lam xây năm 1790.", "UNKNOWN"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lam xây năm 1970.", "CONTRADICTED"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lam dự kiến được xây năm 1790.", "UNKNOWN"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lam xây năm 1790 hay 1791?", "UNKNOWN"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lan được xây năm 1790.", "UNKNOWN"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lam ghi nhận Chùa Lan xây năm 1790.", "UNKNOWN"),
    ("Chùa Lam được xây năm 1790.", "Chùa Lam xây ngày 3/5/1790.", "UNKNOWN"),
    ("Chùa Lam xây ngày 3/5/1790.", "Chùa Lam xây năm 1790.", "ENTAILED"),
    ("Chùa Lam xây ngày 3 tháng 5 năm 1790.", "Chùa Lam xây ngày 03/05/1790.", "ENTAILED"),
    ("Chùa Lam xây ngày 3/5/1790.", "Chùa Lam xây ngày 5/3/1790.", "CONTRADICTED"),
    ("Chùa Lam xây năm 1790.", "Chùa Lam xây ngày 31/2/1790.", "UNKNOWN"),
    ("Chùa Lam xây năm 1790.", "Chùa Lam xây năm 1790. Chùa Lam xây năm 1717.", "CONTRADICTED"),
    ("Chùa Lam được xây thời xưa.", "Chùa Lam xây năm 1790.", "UNKNOWN"),
    ("Chùa Lam được xây khoảng năm 1790.", "Chùa Lam xây năm 1790.", "UNKNOWN"),
])
def test_compare(fact, answer, expected):
    assert check(fact, answer)["verdict"] == expected


def test_century_boundary_and_precision():
    q = "Chùa Lam được xây vào thế kỷ nào?"
    fact = "Chùa Lam được xây năm 1800."
    assert check(fact, "Chùa Lam xây thế kỷ XVIII.", q)["verdict"] == "ENTAILED"
    assert check(fact, "Chùa Lam xây thế kỷ XIX.", q)["verdict"] == "CONTRADICTED"
    assert check(fact, fact, "Chùa Lam xây ngày nào?")["verdict"] == "UNKNOWN"


def test_conflicting_sources_do_not_certify_matching_answer():
    rows = [dict(subject="Chùa Lam", fact=f"Chùa Lam xây năm {year}.") for year in [1790, 1800]]
    probe, = temporal_checks("Chùa Lam xây năm nào?", ["construction_date"], rows[0]["fact"], rows)
    assert (probe["reason"], probe["verdict"]) == ("SOURCE_CONFLICT", "UNKNOWN")


def test_separate_subjects_and_independent_questions():
    rows = [dict(subject=s, fact=f"{s} xây năm {y}.") for s,y in [("Cầu Lam", 1790), ("Cầu Sen", 1820)]]
    query = "Cầu Lam và Cầu Sen được xây năm nào?"
    answer = "Cầu Lam xây năm 1790. Cầu Sen xây năm 1790."
    a, b = temporal_checks(query, ["construction_date"], answer, rows)
    assert a["verdict"] == "ENTAILED" and b["verdict"] == "CONTRADICTED"
    assert all("1790" not in x["question"] and "1820" not in x["question"] for x in [a, b])
    a, b = temporal_checks(query, ["construction_date"], rows[0]["fact"], rows)
    assert b["verdict"] == "UNKNOWN"


def test_different_events_share_subject_without_swapping_dates():
    rows = [dict(subject="Cầu Lam", fact="Cầu Lam khởi công năm 1900 và khánh thành năm 1902.")]
    q = "Cầu Lam khởi công và khánh thành khi nào?"
    probes = temporal_checks(q, temporal_fields(q), "Cầu Lam khởi công năm 1902 và khánh thành năm 1900.", rows)
    assert len(probes) == 2
    assert all(p["verdict"] == "CONTRADICTED" for p in probes)
    probes = temporal_checks(q, temporal_fields(q), rows[0]["fact"], rows)
    assert all(p["verdict"] == "ENTAILED" for p in probes)


def test_cannot_invent_a_missing_authority():
    probe, = temporal_checks("Cầu Lam xây năm nào?", ["construction_date"], "Cầu Lam xây năm 1790.", [])
    assert probe["verdict"] == "UNKNOWN"


def test_independent_subject_event_pairs():
    rows = [dict(subject="Cầu Lam", fact="Cầu Lam khởi công năm 1920."),
            dict(subject="Cầu Sen", fact="Cầu Sen hoàn thành năm 1930.")]
    q = "Cầu Lam khởi công năm nào và Cầu Sen hoàn thành năm nào?"
    probes = temporal_checks(q, temporal_fields(q), " ".join(r["fact"] for r in rows), rows)
    assert len(probes) == 2
    assert all(p["verdict"] == "ENTAILED" for p in probes)


def test_missing_member_in_named_pair():
    rows = [dict(subject="Cầu Lam", fact="Cầu Lam khởi công năm 1920.")]
    q = "Cầu Lam và Cầu Sen khởi công năm nào?"
    probes = temporal_checks(q, temporal_fields(q), rows[0]["fact"], rows)
    assert [p["verdict"] for p in probes] == ["ENTAILED", "UNKNOWN"]


def test_wrong_role_neither_educational_registration_nor_national_ranking_implies_unesco():
    q = "Chùa Lam được UNESCO ghi danh năm nào?"
    source = "Chùa Lam được UNESCO ghi danh năm 2010."
    for answer in ["Chùa Lam được xếp hạng di tích quốc gia năm 2010.", "Chùa Lam ghi danh năm 2010."]:
        assert check(source, answer, q, "inscription_date")["verdict"] == "UNKNOWN"
