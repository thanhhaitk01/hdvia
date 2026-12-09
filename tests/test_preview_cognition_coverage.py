"""Isolated preview evidence evaluation. Scores are QA metrics, not release acceptance."""
from collections import defaultdict, deque
import json
from pathlib import Path
from knowledge_layer import load_typed_claims
from knowledge_recognition import recognize
from knowledge_cognition import BY_ID, plan_query, synthesize

def test_staged_seed_requires_all_preview_gates(monkeypatch):
    published = json.loads(Path("data/warehouse/typed_knowledge_seed_v3.json").read_text(encoding="utf8"))
    approved = {r["knowledge_id"] for r in published["records"] if r.get("publication_status") == "APPROVED_FOR_PUBLICATION"}
    assert len(approved) == 11
    for env, flag, enabled in [("production", "1", "1"), ("preview","0","1"),
                               ("preview","1","0"), ("preview","1","1")]:
        monkeypatch.setenv("VERCEL_ENV", env)
        monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", flag)
        monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", enabled)
        ids = {r["knowledge_id"] for r in load_typed_claims()}
        seed = json.loads(Path("data/staging/beta3/typed_knowledge_seed_v3.json").read_text(encoding="utf8"))
        staged = {r["knowledge_id"] for r in seed["records"]}
        if (env,flag,enabled) == ("preview","1","1"):
            assert len(ids & staged) >= 500
        else:
            assert not (ids & (staged - approved)), "unpublished staging claim leaked outside isolated preview"
            assert approved <= ids, "approved production batch missing"

def test_one_hundred_subject_facet_queries(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV","preview")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW","1")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED","1")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    # Use distinct subject/topic pairs, round-robin across subjects. Record all
    # misses rather than silently skipping failed recognition or retrieval.
    groups = defaultdict(deque)
    seen = set()
    for claim in load_typed_claims():
        eid, tid = claim["entity_id"], claim["topic_id"]
        if (eid,tid) in seen or tid not in BY_ID or not BY_ID[tid][2]:
            continue
        name = claim.get("entity")
        if not isinstance(name,str) or not name.strip():
            continue
        seen.add((eid,tid))
        groups[eid].append((name,tid))
    cases = []
    while groups and len(cases) < 100:
        for eid in list(groups):
            name,tid = groups[eid].popleft()
            cases.append((eid,tid,f"{BY_ID[tid][2][0]} của {name}"))
            if not groups[eid]: del groups[eid]
            if len(cases) == 100: break
    assert len(cases) == 100
    metrics = dict(total=100, identity=0, requested_facet=0, supported_answer=0, cross_subject=0)
    misses = []
    for eid, tid, q in cases:
        recognition = recognize(q)
        entities = {e["entity_id"] for e in recognition["entities"]}
        if eid not in entities or recognition["ambiguities"] or recognition["unresolved_specific"]:
            misses.append({"query":q,"stage":"identity"})
            continue
        metrics["identity"] += 1
        plan = plan_query(q, recognition, "GENERAL_QA")
        if not plan or not any(j["entity"]["entity_id"] == eid and j["facet"] == tid for j in plan.get("jobs",[])):
            misses.append({"query":q,"stage":"facet"})
            continue
        metrics["requested_facet"] += 1
        response = synthesize(plan)
        evidence = response.get("knowledge_evidence",[])
        if any(e.get("entity_id") not in entities for e in evidence):
            metrics["cross_subject"] += 1
        if any(e.get("entity_id") == eid and e.get("claim_key") == tid and e.get("fact") for e in evidence):
            metrics["supported_answer"] += 1
        else:
            misses.append({"query":q,"stage":"evidence"})
    print("HDVIA_COGNITION_QA", json.dumps({"metrics":metrics,"misses":misses},ensure_ascii=False))
    assert metrics["cross_subject"] == 0
    # Coverage counts are reported without asserting an invented pass rate.
