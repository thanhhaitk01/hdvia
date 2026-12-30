import json

import knowledge_layer
from knowledge_layer import search_knowledge, answer_from_knowledge


def test_knowledge_base_has_central_vietnam_seed_data():
    hits = search_knowledge("Huế lịch sử cố đô")
    assert hits
    assert any("Huế" in x["destination"] for x in hits)


def test_knowledge_answer_is_retrieval_not_empty():
    answer, hits = answer_from_knowledge("Hội An ẩm thực")
    assert hits
    assert "Kho tri thức" not in answer
    assert "Khám Phá Di Sản" not in answer


def test_verified_knowledge_ledger_is_loaded_but_candidates_are_excluded(monkeypatch, tmp_path):
    ledger = tmp_path / "validated_knowledge.jsonl"
    rows = [
        {
            "knowledge_id": "k:people-danang",
            "entity_id": "dst:da-nang",
            "entity": "Đà Nẵng",
            "domain": "PEOPLE",
            "topic_id": "topic:17",
            "question": "Cộng đồng nào gắn với Đà Nẵng?",
            "value": "Cộng đồng cư dân ven biển gắn với hoạt động đánh bắt và dịch vụ hàng hải.",
            "status": "VERIFIED",
            "sources": ["https://example.invalid/people"],
            "provenance": [{"source": "QA", "url": "https://example.invalid/people", "locator": "Section 1"}],
        },
        {
            "knowledge_id": "k:candidate-danang",
            "entity": "Đà Nẵng",
            "domain": "PEOPLE",
            "question": "Thông tin chưa kiểm chứng",
            "value": "Nội dung chưa được xác minh.",
            "status": "CANDIDATE",
            "sources": ["source-a"],
        },
    ]
    ledger.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(knowledge_layer, "VERIFIED_KNOWLEDGE_FILE", str(ledger))
    knowledge_layer.load_verified_knowledge.cache_clear()
    knowledge_layer._knowledge_index.cache_clear()
    knowledge_layer._search_knowledge_cached.cache_clear()
    try:
        hits = search_knowledge("Cộng đồng cư dân ven biển Đà Nẵng", intent="PEOPLE")
        verified = [row for row in hits if row.get("id") == "k:people-danang"]
        assert verified
        assert verified[0]["status"] == "VERIFIED"
        assert verified[0]["source_type"] == "verified_knowledge"
        assert not any(row.get("id") == "k:candidate-danang" for row in hits)
    finally:
        knowledge_layer.load_verified_knowledge.cache_clear()
        knowledge_layer._knowledge_index.cache_clear()
        knowledge_layer._search_knowledge_cached.cache_clear()


def test_promoted_verified_record_retains_its_domain(tmp_path):
    from knowledge_promotion_engine import KnowledgePromotionEngine

    promoter = KnowledgePromotionEngine(tmp_path)
    result = promoter.promote(
        {
            "entity_id": "danang",
            "entity": "Đà Nẵng",
            "domain": "PEOPLE",
            "question": "Cộng đồng nào gắn với Đà Nẵng?",
        },
        {
            "status": "VERIFIED",
            "confidence": 0.91,
            "evidence_grade": "A",
            "selected": {"value": "Nội dung đã được đối chiếu."},
            "evidence": [{"source": "source-a"}, {"source": "source-b"}],
            "source_family_names": ["official", "academic"],
        },
    )
    assert result["promoted"] is True
    assert result["record"]["domain"] == "PEOPLE"

def test_zero_overlap_rows_skip_expensive_text_assembly(monkeypatch):
    # Count metadata reads, not machine-dependent wall time.
    class Nonmatching(dict):
        def get(self, *args, **kwargs):
            raise AssertionError("A zero-overlap row must not be rescored")
    rows = [(Nonmatching(), {"khác"}) for _ in range(1000)]
    rows += [({"id": "z", "title": "Huế", "destination": "Huế",
               "summary": "Huế", "status": "VERIFIED"}, {"huế"}),
             ({"id": "a", "title": "Huế", "destination": "Huế",
               "summary": "Huế", "status": "VERIFIED"}, {"huế"})]
    monkeypatch.setattr(knowledge_layer, "_knowledge_index", lambda revision: rows)
    knowledge_layer._search_knowledge_cached.cache_clear()
    try:
        hits = knowledge_layer._search_knowledge_cached("huế", 5, "HISTORY", ("fixture",))
        assert [x["id"] for x in hits] == ["a", "z"]
    finally:
        knowledge_layer._search_knowledge_cached.cache_clear()


def test_reference_fallback_tokenizes_query_once(monkeypatch):
    original = knowledge_layer._tokens
    calls = []
    def tokens(value):
        calls.append(value)
        return original(value)
    monkeypatch.setattr(knowledge_layer, "_tokens", tokens)
    monkeypatch.setattr(knowledge_layer, "_public_revisions", lambda: (("fixture-seed", "MISSING"), ("fixture-ledger", "MISSING")))
    monkeypatch.setattr(knowledge_layer, "_search_knowledge_cached", lambda *args: ())
    monkeypatch.setattr(knowledge_layer, "catalog_entries", lambda query: [])
    monkeypatch.setattr(knowledge_layer, "load_reference_warehouse", lambda: [
        {"knowledge_id": str(i), "title": "Không liên quan", "content": "Nội dung"} for i in range(50)
    ] + [{"knowledge_id": "exact", "title": "huế", "content": "Thông tin", "status": "REFERENCE"}])
    hits = knowledge_layer.search_knowledge("huế", limit=5)
    assert [h["id"] for h in hits] == ["exact"]
    assert hits[0]["source_type"] == "editorial_reference"
    assert calls.count("huế") == 1


def test_exact_place_index_preserves_filter_order_and_avoids_scan(monkeypatch):
    import knowledge_layer as mod
    records = [
        {"id": "a", "destination": "Huế", "status": "VERIFIED"},
        {"id": "b", "place": "Đà Nẵng", "status": "VERIFIED"},
        {"id": "c", "destination": "Huế", "status": "REFERENCE"},
        {"id": "d", "destination": "Huế", "source_type": "editorial_reference"},
        {"id": "e", "destination": "Huế", "status": "REVOKED"},
        {"id": "f", "destination": "Huế"},
    ] + [{"id": str(n), "destination": f"Fixture {n}"} for n in range(10404)]
    idx = mod._KnowledgeIndex((r, set()) for r in records)
    monkeypatch.setattr(mod, "_knowledge_index", lambda revision: idx)
    def no_scan(self):
        raise AssertionError("Exact lookup must not scan unrelated rows")
    monkeypatch.setattr(mod._KnowledgeIndex, "__iter__", no_scan)
    mod._exact_place_claims.cache_clear()
    try:
        hits = mod._exact_place_claims(("đà nẵng", "huế"), ("fixture:1",))
        # Missing status is no longer implicit verification. The same
        # bounded exact lookup still avoids scanning unrelated rows.
        assert [row["id"] for row in hits] == ["a", "b"]
        assert mod._exact_place_claims(("missing",), ("fixture:1",)) == ()
    finally:
        mod._exact_place_claims.cache_clear()


def test_bounded_search_top_k_matches_stable_full_sort(monkeypatch):
    import heapq
    import knowledge_layer as mod
    # Many overlapping rows, including deliberately repeated IDs and score
    # ties. Ranking and source priority must remain exactly unchanged.
    rows = []
    for i in range(10404):
        item = {"id": str(i % 23), "title": "Huế lịch sử" if i % 3 else "Huế",
                "destination": "Huế" if i % 2 else "Địa phương khác",
                "summary": "Di sản triều đại" if i % 5 else "Ẩm thực",
                "category": "lịch sử" if i % 7 else "văn hóa",
                "status": "REFERENCE" if i % 4 == 0 else "VERIFIED",
                "ordinal": i}
        rows.append((item, {"huế", "lịch", "sử"} if i % 8 else {"khác"}))
    monkeypatch.setattr(mod, "_knowledge_index", lambda revision: rows)
    mod._search_knowledge_cached.cache_clear()
    try:
        actual = {k: mod._search_knowledge_cached("huế lịch sử", k, "HISTORY", ("bounded",))
                  for k in (0, 1, 5, 30)}
        def full_sort(n, iterable, key=None):
            return sorted(iterable, key=key)[:n]
        monkeypatch.setattr(heapq, "nsmallest", full_sort)
        expected = {k: mod._search_knowledge_cached("huế lịch sử", k, "HISTORY", ("full",))
                    for k in actual}
        assert actual == expected
        assert all(len(actual[k]) == k for k in actual)
    finally:
        mod._search_knowledge_cached.cache_clear()


def test_token_postings_sparse_dense_and_missing_preserve_full_scan(monkeypatch):
    import knowledge_layer as mod
    rows = []
    for n in range(10404):
        tokens = {"chung"}
        if n % 1301 == 0:
            tokens.add("huế")
        if n % 1703 == 0:
            tokens.add("di")
        item = {"id": str(n % 17), "title": "Huế di sản",
                "destination": "Huế", "summary": "Di sản",
                "status": "VERIFIED", "ordinal": n}
        rows.append((item, tokens))
    idx = mod._KnowledgeIndex(rows)
    assert idx.token_postings is not None
    expected = [r for r in rows if r[1] & {"huế", "di"}]
    assert list(idx.candidate_rows({"huế", "di"})) == expected
    assert len(expected) < 20
    assert idx.candidate_rows({"chung"}) is idx
    assert list(idx.candidate_rows({"unknown"})) == []
    monkeypatch.setattr(mod, "_knowledge_index", lambda rev: rows)
    mod._search_knowledge_cached.cache_clear()
    try:
        queries = ("huế di", "chung", "unknown")
        baseline = [mod._search_knowledge_cached(q, 5, "HISTORY", ("linear",)) for q in queries]
        monkeypatch.setattr(mod, "_knowledge_index", lambda rev: idx)
        actual = [mod._search_knowledge_cached(q, 5, "HISTORY", ("indexed",)) for q in queries]
        assert actual == baseline
        # The sparse lookup must not iterate over the whole store.
        def no_scan(self):
            raise AssertionError("Unexpected full scan")
        monkeypatch.setattr(mod._KnowledgeIndex, "__iter__", no_scan)
        assert list(idx.candidate_rows({"huế", "di"})) == expected
    finally:
        mod._search_knowledge_cached.cache_clear()


def test_token_postings_small_or_over_budget_use_existing_scan():
    import knowledge_layer as mod
    small = mod._KnowledgeIndex([({"id": "a"}, {"huế"})])
    assert small.token_postings is None
    assert small.candidate_rows({"huế"}) is small
    # Exceed the vocabulary allowance without a large membership allocation.
    large_vocab = mod._KnowledgeIndex(
        ({"id": str(i)}, {f"token:{i}:{j}" for j in range(50)}) for i in range(1024))
    assert large_vocab.token_postings is None
    assert large_vocab.candidate_rows({"unknown"}) is large_vocab


def test_legacy_index_does_not_flatten_typed_scope(monkeypatch):
    mod = knowledge_layer
    base = {"knowledge_id":"qa:plain","entity_id":"qa:a","entity":"Fixture A",
            "topic_id":"topic:09","domain":"HISTORY","value":"Reviewed fixture",
            "status":"VERIFIED","sources":["https://example.invalid/a"],
            "provenance":[{"url":"https://example.invalid/a","source":"QA","locator":"p1"}]}
    rows = [(base,True)]
    for field,value in (("related_entity_id","qa:b"),("as_of","2025"),
                        ("scope","Former boundary"),("valid_from","2025-07-01"),("unit","person")):
        rows.append((dict(base,knowledge_id="qa:"+field,**{field:value}),True))
    monkeypatch.setattr(mod,"_current_public_claims",lambda *args:rows)
    mod.load_verified_knowledge.cache_clear()
    try:
        result = mod._load_verified_knowledge_revision(("fixture-seed","fixture-ledger"))
        assert [r["id"] for r in result] == ["qa:plain"]
    finally:
        mod.load_verified_knowledge.cache_clear()


def test_exact_entity_index_retrieves_alias_and_rejects_same_name_other_identity(monkeypatch):
    import knowledge_layer as mod
    rows=[
        {"id":"alias","entity_id":"qa:correct","destination":"Tên lịch sử","status":"VERIFIED"},
        {"id":"wrong","entity_id":"qa:other","destination":"Điểm mẫu","status":"VERIFIED"},
        {"id":"legacy","destination":"Điểm mẫu","status":"VERIFIED"},
        {"id":"held","entity_id":"qa:correct","destination":"Điểm mẫu","status":"REVOKED"},
    ]
    idx=mod._KnowledgeIndex((r,set()) for r in rows)
    monkeypatch.setattr(mod,"_knowledge_index",lambda rev:idx)
    mod._exact_place_claims.cache_clear()
    try:
        result=mod._exact_place_claims(("điểm mẫu",),("fixture",),("qa:correct",))
        assert [r["id"] for r in result]==["alias","legacy"]
        assert [r["id"] for r in mod._exact_place_claims((),("fixture",),("qa:correct",))]==["alias"]
    finally:
        mod._exact_place_claims.cache_clear()
