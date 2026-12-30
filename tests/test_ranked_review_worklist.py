"""Only failed stable review pointers may prioritize a review; no verdict.""" 
from qa.retrieval_diagnostics import ranked_review_worklist


def pointer(key, rank, scope, topic="topic:25"):
    return {"rank": rank, "topic": topic, "scope_key": key * 64,
            "claim_revision_key": key * 64, "identity_scope": scope}


def check(candidates, *, ok=False, stage="NO_CANDIDATE", requested=("topic:25",), **overrides):
    leads = {"method": "BM25_PRIMARY_RRF_SHADOW", "availability": "REVIEW_ONLY",
             "review_only": True, "score_effect": False, "publication_authorized": False,
             "execution_authorized": False, "count": len(candidates), "candidates": candidates}
    leads.update(overrides)
    return {"ok": ok, "independent_audit": {"retrieval": {
        "stage": stage, "requested_topics": list(requested), "review_leads": leads}}}


def test_ranked_priority_prefers_exact_scope_groups_repeated_failures():
    correct = pointer("a", 2, "SAME_ID")
    other = pointer("b", 1, "OTHER_ID_REVIEW")
    partial = pointer("c", 1, "SAME_ID", "topic:16")
    result = ranked_review_worklist([
        check([other, correct]), check([correct]), check([partial]),
        check([other]), check([correct], ok=True), check([correct], stage="OPERATIONAL"),
        check([correct], publication_authorized=True),
    ])
    assert result["covered_failed_rows"] == 4
    assert result["score_effect"] is False
    assert result["execution_authorized"] is False
    assert result["publication_authorized"] is False
    assert [(g["lane"], g["case_rows"]) for g in result["groups"]] == [
        ("SAME_SCOPE_EVIDENCE_REVIEW", [1, 2]),
        ("SUBJECT_ONLY_REVIEW", [3]),
        ("IDENTITY_REVIEW", [4]),
    ]


def test_unusable_or_forged_leads_are_not_research_tasks():
    invalid = dict(pointer("a", 1, "SAME_ID"), claim_revision_key="unhashed")
    result = ranked_review_worklist([check([invalid]), check([], availability="HELD_INVENTORY"),
                                     check([pointer("a", 1, "UNRESOLVED")], execution_authorized=True)])
    assert result["covered_failed_rows"] == 0
    assert result["groups"] == []
