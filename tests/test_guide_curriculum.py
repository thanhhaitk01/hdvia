from copy import deepcopy
import json
import socket
from unittest.mock import Mock

import pytest

from hdvia_evolution_control import plan
from qa import guide_curriculum as curriculum_contract
from qa.evolution_safety import digest
from qa.guide_curriculum import CATEGORIES, LEVELS, SPLITS, GuideCurriculum
from self_qa_loop import SelfQALoop


def _exercise(split, category, level):
    intro = "Thực hành lời giải giả lập" if split == "development" else "Kiểm định đối chứng tình huống hư cấu"
    return {
        "category": category, "level": level, "split": split,
        "family_id": f"{split}:{category}:{level}",
        "template_id": f"{split}:{category}",
        "fixture_sha256": digest([split, category]),
        "variant": "core" if level == "basic" else
                   "paraphrase" if level == "intermediate" else "counterfactual",
        "prompt": f"{intro} nhóm {category} độ khó {level}.",
        "domain": "HISTORY", "expected_intent": "HISTORY", "expected_status": "VERIFIED",
        "required_text": ["mốc giả lập", "nguồn QA"],
        "forbidden_text": ["bí mật nội bộ"],
    }


@pytest.fixture
def exercise_rows():
    return [_exercise(split, category, level)
            for split in SPLITS for category in CATEGORIES for level in LEVELS]


def _loop(reviewed_answer, *, omit=None, break_socket=False):
    def answer(prompt, *, allow_inline_research):
        assert allow_inline_research is False
        if break_socket:
            with pytest.raises(OSError, match="Self-QA feedback sandbox"):
                socket.create_connection(("example.invalid", 443))
        tail = "" if omit and omit(prompt) else " Nguồn QA đã thấy mốc giả lập."
        return reviewed_answer("nhóm", "topic:09", "HISTORY",
                               "Lịch sử mẫu cho tình huống của hướng dẫn viên." + tail)

    return SelfQALoop(engine=Mock(answer=Mock(side_effect=answer)), brain=Mock())


def _run_round(loop, curriculum, revision, split, *, batches=None):
    receipts = list(batches or [])
    seen = sum(len(batch["receipt"]["rows"]) for batch in receipts)
    while seen < len(curriculum.cases(split)):
        prior = receipts[-1] if receipts else None
        batch = loop.run_curriculum_batch(curriculum, revision, split, limit=7,
                                          prior=prior, expected_prior_sha256=prior["sha256"] if prior else None)
        receipts.append(batch)
        seen += len(batch["receipt"]["rows"])
    return {"target_sha": revision, "batches": receipts}


def _review(curriculum, split, *rounds):
    sha = rounds[-1]["target_sha"]
    result = plan(sha, guide_curriculum_history={
        "curriculum": curriculum, "expected_curriculum_sha256": curriculum.sha256,
        "split": split, "rounds": list(rounds),
    })
    assert result["project_180"]["state"] == "LOCKED_PENDING_1_0_RELEASE_APPROVAL"
    return result["guide_curriculum_review"]


def test_curriculum_split_is_deterministic_and_blocks_disguised_overlap(exercise_rows):
    curriculum = GuideCurriculum("synthetic-v1", exercise_rows)
    assert curriculum.sha256 == GuideCurriculum("synthetic-v1", reversed(exercise_rows)).sha256
    split = "acceptance"
    assert len(curriculum.cases(split)) == 24
    assert all(count == 1 for levels in curriculum.coverage(split).values() for count in levels.values())

    development, acceptance = exercise_rows[0], exercise_rows[-1]
    for field in ("family_id", "template_id", "fixture_sha256"):
        with pytest.raises(ValueError, match="crosses the acceptance boundary"):
            GuideCurriculum("synthetic-v1", [development, {**acceptance, field: development[field]}])
    with pytest.raises(ValueError, match="Repeated normalized"):
        GuideCurriculum("synthetic-v1", [development, {**acceptance, "prompt": development["prompt"].upper()}])
    with pytest.raises(ValueError, match="crosses the acceptance boundary"):
        GuideCurriculum("synthetic-v1", [
            {**development, "prompt": "Điểm hư cấu 102 có gì?"},
            {**acceptance, "prompt": "Có gì, điểm hư cấu 999?"},
        ])
    edited = [*exercise_rows[:-1], {**exercise_rows[-1], "required_text": ["mốc thay thế"]}]
    assert GuideCurriculum("synthetic-v1", edited).sha256 != curriculum.sha256


def test_curriculum_interruption_resumes_from_pinned_artifact_and_holds_partial(exercise_rows, reviewed_answer):
    curriculum = GuideCurriculum("synthetic-v1", exercise_rows)
    split, revision = "development", "a" * 40
    loop = _loop(reviewed_answer, break_socket=True)
    first = loop.run_curriculum_batch(curriculum, revision, split, limit=7)
    incomplete = _review(curriculum, split, {"target_sha": revision, "batches": [first]})
    assert incomplete["state"] == "HOLD_INCOMPLETE_PRACTICE" and incomplete["pending"] == 17
    assert any(task["process_id"] == "28" and task["last_receipt_sha256"] == first["sha256"]
               and not task["execution_authorized"] for task in incomplete["tasks"])
    failing = SelfQALoop(engine=Mock(answer=Mock(side_effect=RuntimeError("simulated interruption"))),
                        brain=Mock())
    with pytest.raises(RuntimeError, match="simulated interruption"):
        failing.run_curriculum_batch(curriculum, revision, split, prior=first,
                                    expected_prior_sha256=first["sha256"])
    with pytest.raises(ValueError, match="last pinned"):
        loop.run_curriculum_batch(curriculum, revision, split, prior=first, expected_prior_sha256="0" * 64)
    changed = deepcopy(first)
    changed["receipt"]["rows"][0]["selfqa_ok"] = False
    with pytest.raises(ValueError, match="Changed guide practice receipt"):
        loop.run_curriculum_batch(curriculum, revision, split, prior=changed, expected_prior_sha256=first["sha256"])
    restored = _run_round(loop, curriculum, revision, split, batches=[first])
    assert restored == _run_round(_loop(reviewed_answer), curriculum, revision, split)
    assert loop.engine.answer.call_count == 24
    with pytest.raises(ValueError, match="gap, replay or invalid range"):
        _review(curriculum, split, {**restored, "batches": restored["batches"][1:]})
    with pytest.raises(ValueError, match="gap, replay or invalid range"):
        _review(curriculum, split, {**restored, "batches": [first, *restored["batches"]]})


def test_curriculum_multicycle_reports_regressions_and_hides_acceptance_review_work(exercise_rows, reviewed_answer):
    curriculum = GuideCurriculum("synthetic-v1", exercise_rows)
    split = "development"
    baseline = _run_round(_loop(reviewed_answer, omit=lambda q: "reasoning" in q or "conversation" in q),
                          curriculum, "a" * 40, split)
    better = _run_round(_loop(reviewed_answer), curriculum, "b" * 40, split)
    regressed = _run_round(_loop(reviewed_answer, omit=lambda q: "evidence_security" in q and "advanced" in q),
                           curriculum, "c" * 40, split)
    recovered = _run_round(_loop(reviewed_answer), curriculum, "d" * 40, split)
    assert _review(curriculum, split, baseline)["rounds"][-1]["rubric_passed"] == 18
    improved = _review(curriculum, split, baseline, better)
    assert improved["state"] == "IMPROVEMENT_REVIEW_REQUIRED"
    assert improved["rounds"][-1]["rubric_passed"] == 24
    mixed = _review(curriculum, split, baseline, regressed)
    assert mixed["state"] == "HOLD_REGRESSION"
    assert mixed["rounds"][-1]["rubric_passed"] == 23
    assert mixed["rounds"][-1]["improved_cases"] == 6 and mixed["open_regression_count"] == 1
    assert mixed["progress"]["evidence_security"]["advanced"]["rubric_passed"] == 0
    assert mixed["tasks"][0]["category"] == "evidence_security"
    history = _review(curriculum, split, baseline, regressed, recovered)
    assert history["state"] == "HOLD_PRIOR_REGRESSION_REVIEW"
    assert history["open_regression_count"] == 0 and history["historical_regression_count"] == 1

    held_out = _run_round(_loop(reviewed_answer, omit=lambda q: "advanced" in q), curriculum, "a" * 40, "acceptance")
    acceptance = _review(curriculum, "acceptance", held_out)
    assert acceptance["rounds"][-1]["rubric_passed"] == 16 and acceptance["tasks"] == []
    assert "development_gaps" not in acceptance and "case_id" not in json.dumps(acceptance)
    assert all(acceptance[key] is False for key in (
        "independent_runner_verified", "execution_authorized", "publication_authorized",
        "data_acquisition_authorized", "integration_authorized", "release_authorized",
        "project_180_authorized", "model_weights_changed",
    ))
    assert acceptance["formal_acceptance"] == "LOCKED"
    with pytest.raises(ValueError, match="receipt identity"):
        _review(curriculum, "acceptance", baseline)


def test_curriculum_capacity_and_coverage_admission(exercise_rows, monkeypatch, reviewed_answer):
    assert curriculum_contract.MAX_EXERCISES == 100_000
    monkeypatch.setattr(curriculum_contract, "MAX_EXERCISES", 2)
    rows = [exercise_rows[0], exercise_rows[-1]]
    curriculum = GuideCurriculum("synthetic-v1", iter(rows))
    baseline = _run_round(_loop(reviewed_answer), curriculum, "a" * 40, "development")
    assert _review(curriculum, "development", baseline)["state"] == "HOLD_INCOMPLETE_CURRICULUM_COVERAGE"
    with pytest.raises(ValueError, match="capacity"):
        GuideCurriculum("synthetic-v1", iter([*rows, exercise_rows[1]]))


def test_counterfactual_acceptance_rejects_replaying_the_development_answer():
    authored = _exercise("development", "tour_operations", "basic")
    hidden = _exercise("acceptance", "tour_operations", "advanced")
    hidden.update(prompt="Tình huống QA hư cấu. Điểm A đóng lối Đông và mở lối Tây. HDV chọn lối nào?",
                  required_text=["đi theo lối tây"], forbidden_text=["đi theo lối đông"])
    curriculum = GuideCurriculum("synthetic-v1", [authored, hidden])

    def make_loop(adapt):
        def answer(prompt, *, allow_inline_research):
            assert not allow_inline_research
            route = "Tây" if adapt and "mở lối Tây" in prompt else "Đông"
            return {"intent": "HISTORY", "data_status": "VERIFIED",
                    "answer": f"Lịch sử mốc giả lập có nguồn QA. Hãy đi theo lối {route}."}

        return SelfQALoop(engine=Mock(answer=Mock(side_effect=answer)), brain=Mock())

    development = _run_round(make_loop(False), curriculum, "a" * 40, "development")
    memorized = _run_round(make_loop(False), curriculum, "a" * 40, "acceptance")
    transferred = _run_round(make_loop(True), curriculum, "b" * 40, "acceptance")
    assert _review(curriculum, "development", development)["rounds"][-1]["rubric_passed"] == 1
    result = _review(curriculum, "acceptance", memorized, transferred)
    assert [entry["rubric_passed"] for entry in result["rounds"]] == [0, 1]
    assert result["state"] == "HOLD_INCOMPLETE_CURRICULUM_COVERAGE" and result["tasks"] == []
    assert "lối Tây" not in json.dumps(result, ensure_ascii=False)
