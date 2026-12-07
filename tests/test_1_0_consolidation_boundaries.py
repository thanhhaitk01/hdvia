from pathlib import Path
from guide_narration_engine import generate_guide_narration
from data.system.real_world_route_matrix import build_real_world_route_matrix
from data.tourism_question_bank_100k import EXPECTED_COUNT
from knowledge_layer import TYPED_SEED_FILE

def test_no_unreviewed_provider_dispatch():
    class Unapproved:
        def ask(self, *args, **kwargs):
            raise AssertionError("unapproved provider called")
    result = generate_guide_narration(Unapproved(), {"name": "QA", "sections": {}})
    assert result["status"] == "PROVIDER_REVIEW_REQUIRED" and not result["ok"]

def test_staging_is_not_runtime_seed():
    assert "staging" not in TYPED_SEED_FILE
    assert not Path(TYPED_SEED_FILE).exists()
    assert Path("data/staging/beta3/typed_knowledge_seed_v3.json").exists()

def test_route_matrix_is_qa_catalog_not_field_evidence():
    rows = build_real_world_route_matrix()
    assert len(rows) == len({r["route_id"] for r in rows})
    assert len(rows) >= 100
    assert {r["condition"] for r in rows} == {"normal", "rain", "peak", "changed_plan"}

def test_question_bank_is_not_exam_answers():
    assert EXPECTED_COUNT == 100000
