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
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data.tourism_question_bank_100k import EXPECTED_COUNT, build
from intelligence_orchestrator import IntelligenceOrchestrator

BENCHMARK_ENTITIES = {
    "GEOGRAPHY": ["Huế", "Đà Nẵng", "Hội An", "Sơn Trà", "Bà Nà Hills"],
    "HISTORY": ["Cố đô Huế", "Thành nhà Hồ", "Hội An", "Đà Nẵng", "Mỹ Sơn"],
    "CULTURE": ["Hội An", "Huế", "Đà Nẵng", "Mỹ Sơn", "Làng cổ Đường Lâm"],
    "ARCHITECTURE": ["Phố cổ Hội An", "Đại Nội Huế", "Cầu Rồng", "Chùa Cầu", "Thánh địa Mỹ Sơn"],
    "FOOD": ["bún bò Huế", "mì Quảng", "cao lầu Hội An", "bánh xèo", "bún chả cá Đà Nẵng"],
    "FESTIVAL": ["Festival Huế", "Lễ hội Quán Thế Âm", "Lễ hội Bà Thu Bồn", "Lễ hội Cầu Ngư", "Lễ hội pháo hoa Đà Nẵng"],
    "TOURISM": ["Đà Nẵng", "Hội An", "Huế", "Sơn Trà", "Bà Nà Hills"],
    "ROUTE": ["Đà Nẵng", "Hội An", "Huế", "Sân bay Đà Nẵng", "Sơn Trà"],
    "WEATHER": ["Đà Nẵng", "Hội An", "Huế", "Sơn Trà", "Bà Nà Hills"],
    "SAFETY": ["Đà Nẵng", "Hội An", "Huế", "Sơn Trà", "Bà Nà Hills"],
    "SERVICE": ["Đà Nẵng", "Hội An", "Huế", "Sơn Trà", "Bà Nà Hills"],
    "MEDIA": ["Đà Nẵng", "Hội An", "Huế", "Sơn Trà", "Bà Nà Hills"],
    "CURRENT": ["Đà Nẵng", "Hội An", "Huế", "Sơn Trà", "Bà Nà Hills"],
    "GENERAL": ["Đà Nẵng", "Hội An", "Huế", "Sơn Trà", "Bà Nà Hills"],
}

def benchmark_entity(domain: str, index: int) -> str:
    values = BENCHMARK_ENTITIES.get(domain, BENCHMARK_ENTITIES["GENERAL"])
    return values[index % len(values)]


def select_sample(rows, sample_size: int):
    # Deterministic stratified sample: take evenly spaced rows so the benchmark
    # touches the full locked corpus instead of only the first domains.
    n = min(max(1, sample_size), len(rows))
    step = len(rows) / n
    return [rows[min(len(rows) - 1, int(i * step))] for i in range(n)]


def _status(item):
    pipeline = item.get("internet_pipeline") or {}
    evidence = pipeline.get("evidence") or {}
    status = str(
        evidence.get("status") or pipeline.get("state") or "UNVERIFIED"
    ).upper()
    return status


def _promoted(item):
    pipeline = item.get("internet_pipeline") or {}
    return bool((pipeline.get("promotion") or {}).get("promoted", False))


def _transition_value(initial, followup):
    order = {
        "LIVE_UNAVAILABLE": 0,
        "UNVERIFIED": 0,
        "CANDIDATE": 1,
        "PROMOTE": 1,
        "CONFLICT": 1,
        "VERIFIED": 2,
    }
    return order.get(followup, 0) > order.get(initial, 0)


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
        "initial_status_counts": {},
        "followup_initial_status_counts": {},
        "followup_status_counts": {},
        "followup_transition_counts": {},
        "followup_verified": 0,
        "followup_promoted": 0,
        "followup_improved": 0,
        "followup_value_rate": 0.0,
        "followup_diagnostics": [],
    }
    rows_out = []
    initial_status_by_question = {}

    for index, row in enumerate(sample):
        entity = benchmark_entity(row["domain"], index)
        task = {
            "task_id": row["question_id"],
            "question_id": row["question_id"],
            # The locked 100K corpus contains abstract question contexts rather
            # than POI slots. Bind each sampled question to a deterministic real
            # Vietnamese tourism entity so this benchmark measures the live
            # acquisition/verification pipeline rather than asking providers to
            # geocode an entire natural-language question.
            "entity": entity,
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

            stats["fetched_tasks"] += 1
            initial_status = _status(initial_item)
            initial_status_by_question[row["question_id"]] = initial_status

            for item in collected:
                pipeline = item.get("internet_pipeline") or {}
                evidence = pipeline.get("evidence") or {}
                status = _status(item)
                round_no = int(item.get("research_round", 1) or 1)
                is_followup = round_no > 1

                stats["research_executions"] += 1
                stats["followup_executions"] += int(is_followup)
                stats["source_observations"] += int(evidence.get("observation_count", 0) or 0)
                stats["independent_source_families"] += int(evidence.get("source_families", 0) or 0)
                stats["verified"] += int(status == "VERIFIED")
                stats["candidate"] += int(status in {"CANDIDATE", "PROMOTE"})
                stats["unverified"] += int(status in {"UNVERIFIED", "LIVE_UNAVAILABLE"})
                stats["conflict"] += int(status == "CONFLICT" or "CONFLICT" in str(evidence))
                stats["promoted"] += int(_promoted(item))
                decision = str((item.get("evaluation") or {}).get("decision", ""))
                stats["research_again"] += int(decision == "RESEARCH_AGAIN")
                stats["escalated"] += int(decision == "ESCALATE")
                stats["live_unavailable"] += len(
                    pipeline.get("fetch", {}).get("live_unavailable") or []
                )
                stats["followup_questions"] += int(
                    (item.get("evaluation") or {}).get("next_questions", 0) or 0
                )

                if is_followup:
                    stats["followup_initial_status_counts"][initial_status] = (
                        stats["followup_initial_status_counts"].get(initial_status, 0) + 1
                    )
                    stats["followup_status_counts"][status] = (
                        stats["followup_status_counts"].get(status, 0) + 1
                    )
                    key = f"{initial_status}→{status}"
                    stats["followup_transition_counts"][key] = (
                        stats["followup_transition_counts"].get(key, 0) + 1
                    )
                    stats["followup_verified"] += int(status == "VERIFIED")
                    stats["followup_promoted"] += int(_promoted(item))
                    stats["followup_improved"] += int(
                        _transition_value(initial_status, status)
                    )
                    stats["followup_diagnostics"].append({
                        "task_id": item.get("task_id"),
                        "question": item.get("question"),
                        "status": status,
                        "previous_status": initial_status,
                        "confidence": evidence.get("confidence", 0),
                        "source_families": evidence.get("source_families", 0),
                        "source_family_names": evidence.get("source_family_names", []),
                        "conflicts": evidence.get("conflicts", 0),
                        "atomic_claim_observations": evidence.get("atomic_claim_observations", 0),
                        "observation_count": evidence.get("observation_count", 0),
                        "sources": [
                            x.get("source") for x in (pipeline.get("fetch", {}).get("observations") or [])
                        ],
                        "conflict_details": evidence.get("conflict_details", []),
                    })

                rows_out.append({
                    "question_id": row["question_id"],
                    "domain": row["domain"],
                    "question": row["question"],
                    "benchmark_entity": entity,
                    "research_round": round_no,
                    "initial_status": initial_status,
                    "status": status,
                    "confidence": evidence.get("confidence", 0),
                    "sources": evidence.get("independent_sources", 0),
                    "source_families": evidence.get("source_families", 0),
                    "promoted": _promoted(item),
                    "evaluation": item.get("evaluation", {}),
                })
        except Exception as exc:
            stats["errors"] += 1
            rows_out.append({
                "question_id": row["question_id"],
                "status": "ERROR",
                "error": str(exc)[:300],
            })

    stats["initial_status_counts"] = dict(Counter(initial_status_by_question.values()))
    stats["followup_value_rate"] = round(
        stats["followup_improved"] / max(1, stats["followup_executions"]), 4
    )
    stats["followup_verified_rate"] = round(
        stats["followup_verified"] / max(1, stats["followup_executions"]), 4
    )
    stats["followup_promotion_rate"] = round(
        stats["followup_promoted"] / max(1, stats["followup_executions"]), 4
    )
    stats["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    stats["verified_rate"] = round(
        stats["verified"] / max(1, stats["fetched_tasks"]), 4
    )
    stats["error_rate"] = round(
        stats["errors"] / max(1, len(sample)), 4
    )

    out = ROOT / "data" / "acquisition" / "live_research_100k_benchmark.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"summary": stats, "results": rows_out}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    assert stats["errors"] == 0, f"Live research errors: {stats['errors']}"
