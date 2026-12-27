"""Synthetic, approved premise fragments. No private evaluation data."""
import pytest

from qa.detail_inference import detail_checks

BRIDGE = "Cầu An"
DESIGN = "Cầu An do Nguyễn Hữu Nam thiết kế."
Q = "Ai thiết kế Cầu An?"
DISH = "bánh trà"
RECIPE = "Một suất bánh trà gồm 100 gam bột, 30 g đường và 5 gam trà."
QR = "Một suất bánh trà cần bao nhiêu gam cho từng nguyên liệu?"


def probe(field, subject, query, source, answer):
    records = [dict(subject=subject, fact=part) for part in source.split("|")]
    return detail_checks(query, [field], answer, records)


@pytest.mark.parametrize("answer,expected", [
    ("Nguyễn Hữu Nam thiết kế Cầu An.", "ENTAILED"),
    ("Người thiết kế Cầu An là Nguyễn Hữu Nam.", "ENTAILED"),
    ("Cầu An được thiết kế bởi ông Nguyễn Hữu Nam.", "ENTAILED"),
    ("Cầu An do Nguyễn Hữu Năm thiết kế.", "CONTRADICTED"),
    ("Cầu An không do Nguyễn Hữu Nam thiết kế.", "CONTRADICTED"),
    ("Nguyễn Hữu Nam không thiết kế Cầu An.", "CONTRADICTED"),
    ("Cầu Bình do Nguyễn Hữu Nam thiết kế.", "UNKNOWN"),
    ("Cầu An do Nguyễn Hữu Nam xây dựng.", "UNKNOWN"),
    ("Cầu An có thể do Nguyễn Hữu Nam thiết kế.", "UNKNOWN"),
    ("Ai thiết kế Cầu An?", "UNKNOWN"),
    ("Cầu An do Nguyễn Hữu Nam thiết kế? Chưa rõ.", "UNKNOWN"),
    ("Cầu An do Nguyễn Hữu Nam thiết kế. Nguyễn Hữu Nam không thiết kế Cầu An.", "CONTRADICTED"),
])
def test_role_inference(answer, expected):
    check, = probe("designer", BRIDGE, Q, DESIGN, answer)
    assert check["verdict"] == expected
    assert "Nam" not in check["question"] and check["question"].endswith("?")


@pytest.mark.parametrize("premise", [
    "Nguyễn Hữu Nam thiết kế Cầu Bình.",
    "Chưa rõ Nguyễn Hữu Nam thiết kế Cầu An.",
    DESIGN + "|Trần Tuấn Minh thiết kế Cầu An.",
    "Nguyễn Hữu Nam là người đầu tiên qua Cầu An.",
])
def test_unbound_or_conflicting_source(premise):
    result, = probe("designer", BRIDGE, Q, premise, DESIGN)
    assert result["verdict"] == "UNKNOWN"


def test_subjects_not_pooled():
    query = "Ai thiết kế Cầu An và Cầu Bình?"
    rows = [dict(subject=BRIDGE, fact=DESIGN), dict(subject="Cầu Bình", fact="Trần Tuấn Minh thiết kế Cầu Bình.")]
    checks = detail_checks(query, ["designer"], DESIGN, rows)
    assert [x["verdict"] for x in checks] == ["ENTAILED", "UNKNOWN"]
    assert detail_checks(query, ["designer"], DESIGN, rows[:1])[0]["verdict"] == "UNKNOWN"


def test_creator_not_designer():
    question = "Ai nghĩ ra bánh trà?"
    premise = "Bánh trà do Bùi Thu Trà sáng tạo."
    checks = probe("creator", DISH, question, premise, "Bùi Thu Trà nghĩ ra bánh trà.")
    assert checks[0]["verdict"] == "ENTAILED"
    assert probe("creator", DISH, question, premise, DESIGN)[0]["verdict"] == "UNKNOWN"


@pytest.mark.parametrize("answer,expected", [
    ("Lễ An có 12 nhân chứng.", "ENTAILED"),
    ("Có 13 người chứng kiến Lễ An.", "CONTRADICTED"),
    ("12 người mục kích Lễ An.", "ENTAILED"),
    ("Lễ An có 12 người tham dự.", "UNKNOWN"),
    ("Có 12 người chứng kiến Lễ Bình.", "UNKNOWN"),
    ("Lễ An có khoảng 12 nhân chứng.", "UNKNOWN"),
])
def test_witness_count(answer, expected):
    checks = probe("witness_count", "Lễ An", "Có bao nhiêu người chứng kiến Lễ An?",
                   "Có 12 người chứng kiến Lễ An.", answer)
    assert checks[0]["verdict"] == expected


def test_every_ingredient_independent():
    answer = "Bánh trà cho 1 suất gồm trà 5 g, đường 30 g và bột 100 gram."
    checks = probe("recipe_amount", DISH, QR, RECIPE, answer)
    assert len(checks) == 3 and all(c["verdict"] == "ENTAILED" for c in checks)
    assert not any("100" in c["question"] for c in checks)
    missing = probe("recipe_amount", DISH, QR, RECIPE, "Một suất bánh trà gồm 100 g bột.")
    assert sum(c["reason"] == "INGREDIENT_MISSING" for c in missing) == 2
    assert any(c["reason"] == "EXTRA_INGREDIENT" for c in
               probe("recipe_amount", DISH, QR, RECIPE, answer.replace(".", ", 5 g muối.")))


@pytest.mark.parametrize("replacement,reason", [
    ("50 g đường", "AMOUNT_MISMATCH"), ("30 ml đường", "UNIT_MISMATCH"),
    ("30 kg đường", "UNIT_MISMATCH"),
])
def test_recipe_mismatch(replacement, reason):
    checks = probe("recipe_amount", DISH, QR, RECIPE, RECIPE.replace("30 g đường", replacement))
    assert any(c["reason"] == reason for c in checks)


def test_serving_is_not_a_scaling_hint():
    checks = probe("recipe_amount", DISH, QR, RECIPE, RECIPE.replace("Một suất", "3 suất"))
    assert all(c["verdict"] == "UNKNOWN" for c in checks)


def test_no_explicit_roster_or_members():
    for premise in ["Một suất bánh trà gồm 30 g đường.", "Bánh trà có 30 g đường và bột."]:
        assert probe("recipe_amount", DISH, QR, premise, premise)[0]["verdict"] == "UNKNOWN"
    assert probe("designer", BRIDGE, "Ai thiết kế từng cây cầu tại Cầu An?", DESIGN, DESIGN)[0]["verdict"] == "UNKNOWN"


def test_scope_is_bounded():
    assert detail_checks("Năm nào?", ["birth_date"], "", []) == []
    assert len(detail_checks(Q, ["designer", "creator"], DESIGN, [])) == 2


def test_first_creator_requires_explicit_priority():
    query = "Ai là người đầu tiên sáng tạo bánh trà?"
    basic = "Trần Ngọc Mai sáng tạo bánh trà."
    first = "Trần Ngọc Mai là người đầu tiên sáng tạo bánh trà."
    assert probe("creator", DISH, query, basic, first)[0]["verdict"] == "UNKNOWN"
    check, = probe("creator", DISH, query, first, first)
    assert check["verdict"] == "ENTAILED"
    assert "đầu tiên" in check["question"] and "Mai" not in check["question"]


def test_duplicate_identity_and_ambiguous_answer_abstain():
    conflicting = [dict(entity_id=str(k), subject=BRIDGE, fact=DESIGN) for k in range(2)]
    assert detail_checks(Q, ["designer"], DESIGN, conflicting)[0]["verdict"] == "UNKNOWN"
    claims = DESIGN + " Phạm Hoàng An thiết kế Cầu An."
    assert probe("designer", BRIDGE, Q, DESIGN, claims)[0]["verdict"] == "UNKNOWN"


def test_numeric_equality_preserves_units():
    premise = "Bánh trà gồm 3,5 g trà và 120 g bột cho 1 suất."
    answer = "Một suất bánh trà gồm bột 120 gram và trà 3.50 g."
    assert all(c["verdict"] == "ENTAILED" for c in probe("recipe_amount", DISH, QR, premise, answer))


def test_uncertain_and_unsupported_data_cannot_grant_a_pass():
    assert detail_checks(Q, ["designer"], DESIGN, [42, {}, None])[0]["verdict"] == "UNKNOWN"
    assert detail_checks(Q, ["designer"], "x" * 32001, [])[0]["reason"] == "INPUT_LIMIT"
    assert probe("creator", DISH, "Ai nghĩ ra bánh trà?",
                 "Bánh trà do Bùi Thu Trà sáng tạo.",
                 "Bánh trà được cho là do Bùi Thu Trà sáng tạo.")[0]["verdict"] == "UNKNOWN"
