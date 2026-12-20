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
    from reviewed_heritage_claims import compile_reviewed_claims
    batch_ids = {r["knowledge_id"] for r in compile_reviewed_claims()}
    assert len(batch_ids) == 34
    assert batch_ids <= approved
    from reviewed_heritage_claims import compile_reviewed_depth_claims
    depth_ids={r["knowledge_id"] for r in compile_reviewed_depth_claims()}
    assert len(depth_ids)==24 and depth_ids <= approved
    assert not (depth_ids & batch_ids)
    assert len(approved - batch_ids - depth_ids) == 74
    assert {"typed-v3:dst:hoi-an:topic:27", "typed-v3:dst:da-nang:topic:27", "typed-v3:adm:79:topic:27"} <= approved
    assert {"typed-v3:dst:ha-noi:topic:27", "typed-v3:dst:hue:topic:27"} <= approved
    assert set(["typed-v3:dst:hue:topic:26/origin","typed-v3:dst:hue:topic:26/serving","typed-v3:dst:ha-noi:topic:26/origin","typed-v3:dst:ha-noi:topic:26/serving","typed-v3:dst:ha-long:topic:26/origin","typed-v3:dst:ha-long:topic:26/serving","typed-v3:dst:da-lat:topic:26/origin","typed-v3:dst:da-lat:topic:26/serving","typed-v3:adm:79:topic:26/origin","typed-v3:adm:79:topic:26/serving","typed-v3:rec:447e8be38c9a259a1644:topic:26/origin","typed-v3:rec:447e8be38c9a259a1644:topic:26/serving"]) <= approved
    assert set(["typed-v3:dst:da-nang:topic:26/origin","typed-v3:dst:da-nang:topic:26/serving","typed-v3:dst:hoi-an:topic:26/origin","typed-v3:dst:hoi-an:topic:26/serving"]) <= approved
    assert set(["typed-v3:dst:hoi-an:topic:09","typed-v3:dst:hue:topic:09","typed-v3:dst:ha-noi:topic:09","typed-v3:dst:ha-long:topic:09","typed-v3:adm:79:topic:09","typed-v3:rec:447e8be38c9a259a1644:topic:09"]) <= approved
    assert "typed-v3:adm:86:topic:25" in approved
    assert {"typed-v3:adm:46:topic:09","typed-v3:adm:46:topic:12","typed-v3:rec:ab1ffcbfe6ade4db2285:topic:09"} <= approved
    assert {"typed-v3:adm:79:topic:03/seasonal_tourism", "typed-v3:rec:447e8be38c9a259a1644:topic:03/seasonal_tourism", "typed-v3:rec:447e8be38c9a259a1644:topic:36/site_interpretation"} <= approved
    assert {"typed-v3:dst:da-nang:topic:12", "typed-v3:dst:da-lat:topic:12", "typed-v3:dst:da-nang:topic:03/seasonal_tourism"} <= approved
    assert {"typed-v3:dst:da-nang:topic:09", "typed-v3:dst:da-lat:topic:09"} <= approved
    assert {f"typed-v3:{eid}:topic:03/seasonal_tourism" for eid in
            ("dst:hue", "dst:ha-noi", "dst:hoi-an", "dst:da-lat", "dst:ha-long")} <= approved
    assert "typed-v3:adm:40:topic:31/population_total" in approved
    assert {"typed-v3:poi:thanh-toan-covered-bridge:topic:27","typed-v3:poi:local:cu-chi:topic:09","typed-v3:adm:40:topic:31/ethnic_composition","typed-v3:adm:08:topic:19","typed-v3:adm:44:topic:26"} <= approved
    assert {"typed-v3:person:phan-boi-chau:topic:15","typed-v3:person:phan-chau-trinh:topic:15","typed-v3:person:nguyen-thi-thu:topic:15","typed-v3:person:gia-long:topic:15","typed-v3:dynasty:nha-ly:topic:11"} <= approved
    assert {"typed-v3:food:bun-bo-hue:topic:26/origin","typed-v3:food:bun-bo-hue:topic:26/ingredients","typed-v3:food:bun-bo-hue:topic:26/food_preparation","typed-v3:person:nguyen-du:topic:15"} <= approved
    assert {"typed-v3:dynasty:nha-nguyen:topic:11","typed-v3:person:nguyen-trai:topic:15","typed-v3:event:giong-soc-son:topic:19","typed-v3:belief:tho-mau-tam-phu:topic:20"} <= approved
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


def test_natural_questions_without_staging_seed(monkeypatch):
    """Independent natural wording, not selected from available claim rows.

    Measure the production knowledge boundary locally, not live deployment.
    Keep all misses in the denominator and never enable preview-only claims.
    """
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", "0")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "0")
    from knowledge_claims import has_public_evidence
    eligible_claims = {row["knowledge_id"]: row for row in load_typed_claims()
                       if has_public_evidence(row)}
    cases = [
        ("Bún bò Huế có nguồn gốc từ đâu?", "food:bun-bo-hue", "topic:26/origin"),
        ("Nguyên liệu Bún bò Huế gồm những gì?", "food:bun-bo-hue", "topic:26/ingredients"),
        ("Cách chế biến Bún bò Huế thế nào?", "food:bun-bo-hue", "topic:26/food_preparation"),
        ("Bun bo Hue co nguon goc tu dau?", "food:bun-bo-hue", "topic:26/origin"),
        ("Cuộc đời Nguyễn Du", "person:nguyen-du", "topic:15"),
        ("Tiểu sử Nguyễn Trãi", "person:nguyen-trai", "topic:15"),
        ("Sự nghiệp Phan Bội Châu", "person:phan-boi-chau", "topic:15"),
        ("Phan Chau Trinh la ai?", "person:phan-chau-trinh", "topic:15"),
        ("Cuộc đời Nguyễn Thị Thứ", "person:nguyen-thi-thu", "topic:15"),
        ("Vua Gia Long là ai?", "person:gia-long", "topic:15"),
        ("Lễ hội Gióng ở Sóc Sơn", "event:giong-soc-son", "topic:19"),
        ("Tín ngưỡng thờ Mẫu Tam phủ", "belief:tho-mau-tam-phu", "topic:20"),
        ("Kiến trúc Cầu ngói Thanh Toàn", "poi:thanh-toan-covered-bridge", "topic:27"),
        ("Lịch sử Địa đạo Củ Chi", "poi:local:cu-chi", "topic:09"),
        ("Lịch sử Nhà Nguyễn", "dynasty:nha-nguyen", "topic:11"),
        ("Lịch sử Nhà Lý", "dynasty:nha-ly", "topic:11"),
        ("Dân số Tỉnh Nghệ An", "adm:40", "topic:31/population_total"),
        ("Tỉnh Nghệ An có những dân tộc nào?", "adm:40", "topic:31/ethnic_composition"),
        ("Lễ hội Tỉnh Tuyên Quang", "adm:08", "topic:19"),
        ("Ẩm thực Tỉnh Quảng Trị", "adm:44", "topic:26"),
    ]
    # Inspect the isolated seed as an inventory only, never as answer evidence.
    # A matching row is a review lead, not permission to publish it.
    staged = json.loads(Path("data/staging/beta3/typed_knowledge_seed_v3.json")
                        .read_text(encoding="utf8"))["records"]
    staged_pairs = {(row.get("entity_id"), row.get("topic_id")) for row in staged
                    if has_public_evidence(row)}
    leads = json.loads(Path("data/staging/beta3/review_leads_2026-12-09.json")
                       .read_text(encoding="utf8"))["records"]
    lead_pairs = {(row["entity_id"], row["topic_id"]) for row in leads
                  if row["status"] == "CANDIDATE"
                  and row["publication_status"] == "REVIEW_REQUIRED"}
    metrics = dict(total=len(cases), identity=0, requested_facet=0,
                   verified_evidence=0, cross_subject=0, invalid_provenance=0)
    misses = []
    for query, eid, facet in cases:
        rec = recognize(query)
        if (eid not in {e["entity_id"] for e in rec["entities"]}
                or rec["ambiguities"] or rec["unresolved_specific"]):
            misses.append({"query": query, "entity_id": eid, "facet": facet, "stage": "identity"})
            continue
        metrics["identity"] += 1
        plan = plan_query(query, rec, "GENERAL_QA")
        if not plan or not any(j["entity"]["entity_id"] == eid and j["facet"] == facet
                               for j in plan.get("jobs", [])):
            misses.append({"query": query, "entity_id": eid, "facet": facet, "stage": "facet"})
            continue
        metrics["requested_facet"] += 1
        result = synthesize(plan)
        evidence = result.get("knowledge_evidence", [])
        if any(row.get("entity_id") != eid for row in evidence):
            metrics["cross_subject"] += 1
        exact = [row for row in evidence if row.get("entity_id") == eid
                 and row.get("claim_key") == facet and row.get("status") == "VERIFIED"]
        for row in exact:
            ids = row.get("claim_ids") or []
            if not ids or not all(cid in eligible_claims
                                  and eligible_claims[cid]["entity_id"] == eid
                                  and eligible_claims[cid]["topic_id"] == facet for cid in ids):
                metrics["invalid_provenance"] += 1
        if exact:
            metrics["verified_evidence"] += 1
        else:
            misses.append({"query": query, "entity_id": eid, "facet": facet, "stage": "evidence"})
    review_pairs = {}
    for miss in misses:
        key = (miss["entity_id"], miss["facet"])
        entry = review_pairs.setdefault(key, {
            "entity_id": key[0], "facet": key[1], "queries": [],
            "review_action": ("REVIEW_EXISTING_STAGING" if key in staged_pairs else
                              "REVIEW_SOURCE_LEAD" if key in lead_pairs else "FIND_AND_REVIEW_SOURCE"),
            "publication_policy": "REVIEW_REQUIRED",
        })
        entry["queries"].append(miss["query"])
    print("HDVIA_PRODUCTION_KNOWLEDGE_QA", json.dumps(
        {"metrics": metrics, "misses": misses,
         "review_queue": list(review_pairs.values())}, ensure_ascii=False))
    assert metrics["cross_subject"] == 0
    assert metrics["invalid_provenance"] == 0

def test_source_leads_remain_outside_runtime_knowledge(monkeypatch):
    """Source leads are review inputs, never verified data by mere presence."""
    from knowledge_claims import has_public_evidence, public_source_url, explicit_topic_id
    path = Path("data/staging/beta3/review_leads_2026-12-09.json")
    document = json.loads(path.read_text(encoding="utf8"))
    assert document["publication_policy"] == "REVIEW_REQUIRED"
    rows = document["records"]
    assert len(rows) == 12
    pairs = set()
    for row in rows:
        pair = (row["entity_id"], row["topic_id"])
        assert pair not in pairs
        pairs.add(pair)
        assert pair[0] and explicit_topic_id(pair[1]) == pair[1]
        assert row["status"] == "CANDIDATE"
        assert row["publication_status"] == "REVIEW_REQUIRED"
        assert row["proposed_value"].strip() and row["locator"].strip()
        assert row["sources"] and all(public_source_url(url) for url in row["sources"])
        assert not has_public_evidence(row)
        if pair[1] == "topic:31/ethnic_composition":
            assert row["as_of"] and row["scope"]
    for env, flag in (("production", "0"), ("preview", "1")):
        monkeypatch.setenv("VERCEL_ENV", env)
        monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", flag)
        monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", flag)
        loaded = load_typed_claims()
        for row in rows:
            assert not any(claim.get("entity_id") == row["entity_id"]
                           and claim.get("topic_id") == row["topic_id"]
                           and claim.get("value") == row["proposed_value"]
                           for claim in loaded), "Unreviewed source lead leaked into runtime"
