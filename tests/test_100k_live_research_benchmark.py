"""Live research benchmark over the locked 100K tourism question corpus.

Default execution is disabled because it calls external public providers. Set
HDVIA_LIVE_RESEARCH_QA=1 to execute a bounded deterministic sample.

The benchmark does not convert fetched data into truth merely because a source
returned it. It records fetch, evidence, validation, conflicts, promotion and
follow-up states for later inspection.
"""
from __future__ import annotations
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data.tourism_question_bank_100k import EXPECTED_COUNT, build
from intelligence_orchestrator import IntelligenceOrchestrator


def select_sample(rows, sample_size: int):
    # Deterministic stratified sample: take evenly spaced rows so the benchmark
    # touches the full locked corpus instead of only the first domains.
    n = min(max(1, sample_size), len(rows))
    step = len(rows) / n
    return [rows[min(len(rows) - 1, int(i * step))] for i in range(n)]


def test_live_research_sample_from_locked_100k():
    if os.getenv("HDVIA_LIVE_RESEARCH_QA", "").strip() != "1":
        return

    sample_size = int(os.getenv("HDVIA_LIVE_RESEARCH_SAMPLE", "200"))
    source_limit = int(os.getenv("HDVIA_LIVE_RESEARCH_SOURCE_LIMIT", "3"))
    followup_cap = int(os.getenv("HDVIA_LIVE_RESEARCH_FOLLOWUP_CAP", "3"))
    rows = build(EXPECTED_COUNT)
    sample = select_sample(rows, sample_size)

    orch = IntelligenceOrchestrator(ROOT)
    started = time.perf_counter()
    stats = {
        "corpus_version": "100K-TOURISM-QUESTIONS-LOCKED-1.0",
        "corpus_size": len(rows),
        "sample_size": len(sample),
        "source_limit": source_limit,
        "fetched_tasks": 0,
        "live_unavailable": 0,
        "verified": 0,
        "candidate": 0,
        "unverified": 0,
        "conflict": 0,
        "promoted": 0,
        "research_again": 0,
        "escalated": 0,
        "source_observations": 0,
        "independent_source_families": 0,
        "followup_questions": 0,
        "errors": 0,
        "research_executions": 0,
        "followup_executions": 0,
        "followup_execution_cap": followup_cap,
    }
    rows_out = []

    for row in sample:
        task = {
            "task_id": row["question_id"],
            "question_id": row["question_id"],
            # The locked 100K corpus intentionally contains abstract contexts,
            # not a guaranteed POI/entity field. For live discovery, the question
            # itself is the safest searchable entity seed.
            "entity": row["question"],
            "entity_id": row["question_id"],
            "domain": row["domain"],
            "question": row["question"],
            "status": "OPEN",
        }
        try:
            result = orch.execute_research_cycle(
                {"research": {"tasks": [task]}},
                max_tasks=1,
                source_limit=source_limit,
                max_followups_per_round=followup_cap,
            )
            collected = result.get("collected") or []
            initial_item = collected[0] if collected else None
            if not initial_item:
                stats["unverified"] += 1
                continue

            # The orchestrator now executes adaptive follow-ups in later rounds.
            # Aggregate every execution so the benchmark measures the full
            # research cycle rather than only round 1.
            stats["fetched_tasks"] += 1
            for item in collected:
                pipeline = item.get("internet_pipeline") or {}
                evidence = pipeline.get("evidence") or {}
                status = str(evidence.get("status") or pipeline.get("state") or "UNVERIFIED").upper()
                stats["research_executions"] = stats.get("research_executions", 0) + 1
                stats["followup_executions"] += int(item.get("research_round", 1) > 1)
                stats["source_observations"] += int(evidence.get("observation_count", 0) or 0)
                stats["independent_source_families"] += int(evidence.get("source_families", 0) or 0)
                stats["verified"] += int(status == "VERIFIED")
                stats["candidate"] += int(status in {"CANDIDATE", "PROMOTE"})
                stats["unverified"] += int(status in {"UNVERIFIED", "LIVE_UNAVAILABLE"})
                stats["conflict"] += int(status == "CONFLICT" or "CONFLICT" in str(evidence))
                stats["promoted"] += int((pipeline.get("promotion") or {}).get("promoted", False))
                decision = str((item.get("evaluation") or {}).get("decision", ""))
                stats["research_again"] += int(decision == "RESEARCH_AGAIN")
                stats["escalated"] += int(decision == "ESCALATE")
                stats["live_unavailable"] += len(pipeline.get("fetch", {}).get("live_unavailable") or [])
                stats["followup_questions"] += int(item.get("evaluation", {}).get("next_questions", 0) or 0)

                rows_out.append({
                    "question_id": row["question_id"],
                    "domain": row["domain"],
                    "question": row["question"],
                    "research_round": item.get("research_round", 1),
                    "status": status,
                    "confidence": evidence.get("confidence", 0),
                    "sources": evidence.get("independent_sources", 0),
                    "source_families": evidence.get("source_families", 0),
                    "evaluation": item.get("evaluation", {}),
                })
        except Exception as exc:
            stats["errors"] += 1
            rows_out.append({"question_id": row["question_id"], "status": "ERROR", "error": str(exc)[:300]})

    stats["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    stats["verified_rate"] = round(stats["verified"] / max(1, stats["fetched_tasks"]), 4)
    stats["error_rate"] = round(stats["errors"] / max(1, len(sample)), 4)

    out = ROOT / "data" / "acquisition" / "live_research_100k_benchmark.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": stats, "results": rows_out}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    assert stats["errors"] == 0, f"Live research errors: {stats['errors']}"
