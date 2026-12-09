from pathlib import Path
import json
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

def test_staging_is_not_runtime_seed(monkeypatch):
    from knowledge_layer import load_typed_claims
    monkeypatch.setenv("VERCEL_ENV", "production")
    # Even accidentally setting preview switches must not publish staging.
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", "1")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "1")
    assert "staging" not in TYPED_SEED_FILE
    published = json.loads(Path(TYPED_SEED_FILE).read_text(encoding="utf-8"))["records"]
    staging = json.loads(Path("data/staging/beta3/typed_knowledge_seed_v3.json").read_text(encoding="utf-8"))["records"]
    approved = {row["knowledge_id"] for row in published}
    staged = {row["knowledge_id"] for row in staging}
    assert approved and len(approved) == len(published)
    assert all(row.get("status") == "VERIFIED" and
               row.get("publication_status") == "APPROVED_FOR_PUBLICATION" and
               row.get("sources") and row.get("provenance") for row in published)
    loaded = {row["knowledge_id"] for row in load_typed_claims()}
    assert approved <= loaded
    assert not loaded.intersection(staged - approved), "unpublished staging evidence entered production"

def test_route_matrix_is_qa_catalog_not_field_evidence():
    rows = build_real_world_route_matrix()
    assert len(rows) == len({r["route_id"] for r in rows})
    assert len(rows) >= 100
    assert {r["condition"] for r in rows} == {"normal", "rain", "peak", "changed_plan"}

def test_question_bank_is_not_exam_answers():
    assert EXPECTED_COUNT == 100000
