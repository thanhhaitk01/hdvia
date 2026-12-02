"""Claim-focused live benchmark for HDVIA 2.1 adaptive research.

This complements the 100K procedural-question benchmark with concrete factual
tourism claims. It keeps the locked 100K corpus as the source of coverage, but
uses an entity-bound factual research query so provider quality is measurable.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from intelligence_orchestrator import IntelligenceOrchestrator


CLAIM_TASKS = [
    ("GEOGRAPHY", "Đà Nẵng", "Đà Nẵng có tọa độ và đơn vị hành chính nào?"),
    ("GEOGRAPHY", "Huế", "Huế có tọa độ và đơn vị hành chính nào?"),
    ("GEOGRAPHY", "Hội An", "Hội An có tọa độ và đơn vị hành chính nào?"),
    ("HISTORY", "Cố đô Huế", "Cố đô Huế được hình thành và công nhận vào những mốc lịch sử nào?"),
    ("HISTORY", "Hội An", "Hội An có những mốc lịch sử quan trọng nào cần xác minh?"),
    ("CULTURE", "Hội An", "Hội An có giá trị văn hóa đặc trưng nào?"),
    ("CULTURE", "Huế", "Huế có những giá trị văn hóa đặc trưng nào?"),
    ("FOOD", "bún bò Huế", "Bún bò Huế có nguồn gốc và đặc điểm địa phương nào?"),
    ("FOOD", "mì Quảng", "Mì Quảng gắn với địa phương nào và có đặc điểm gì?"),
    ("FOOD", "cao lầu Hội An", "Cao lầu Hội An có nguồn gốc và đặc điểm nào?"),
    ("TOURISM", "Bà Nà Hills", "Bà Nà Hills nằm ở đâu và có những thông tin tham quan cơ bản nào?"),
    ("TOURISM", "Sơn Trà", "Bán đảo Sơn Trà nằm ở đâu và có những đặc điểm du lịch nào?"),
    ("ARCHITECTURE", "Chùa Cầu", "Chùa Cầu ở Hội An có tên gọi và đặc điểm kiến trúc nào?"),
    ("ARCHITECTURE", "Cầu Rồng", "Cầu Rồng ở Đà Nẵng có vị trí và đặc điểm nào?"),
    ("WEATHER", "Đà Nẵng", "Thời tiết hiện tại ở Đà Nẵng được cập nhật như thế nào?"),
    ("WEATHER", "Huế", "Thời tiết hiện tại ở Huế được cập nhật như thế nào?"),
    ("ROUTE", "Đà Nẵng", "Từ Đà Nẵng đến Hội An khoảng bao xa và thời gian di chuyển đường bộ là bao lâu?"),
    ("ROUTE", "Huế", "Từ Huế đến Đà Nẵng khoảng bao xa và thời gian di chuyển đường bộ là bao lâu?"),
    ("MEDIA", "Hội An", "Nguồn ảnh đại diện đáng tin cậy cho Hội An là gì?"),
    ("GENERAL", "Đà Nẵng", "Đà Nẵng có những dữ kiện du lịch cơ bản nào có thể xác minh từ nguồn công khai?"),
]


def _status(item):
    evidence = (item.get("internet_pipeline") or {}).get("evidence") or {}
    return str(evidence.get("status") or "UNVERIFIED").upper()


def test_claim_focused_live_research():
    if os.getenv("HDVIA_CLAIM_LIVE_QA", "").strip() != "1":
        return

    source_limit = int(os.getenv("HDVIA_CLAIM_SOURCE_LIMIT", "3"))
    sample_size = min(
        int(os.getenv("HDVIA_CLAIM_LIVE_SAMPLE", str(len(CLAIM_TASKS)))),
        len(CLAIM_TASKS),
    )
    followup_cap = int(os.getenv("HDVIA_CLAIM_FOLLOWUP_CAP", "2"))

    orch = IntelligenceOrchestrator(ROOT)
    started = time.perf_counter()
    rows = []
    errors = 0

    for i, (domain, entity, question) in enumerate(CLAIM_TASKS[:sample_size]):
        task = {
            "task_id": f"claim-live-{i:03d}",
            "entity": entity,
            "entity_id": f"claim-live-{i:03d}",
            "domain": domain,
            "question": question,
            "status": "OPEN",
        }
        try:
            result = orch.execute_research_cycle(
                {"research": {"tasks": [task]}},
                max_tasks=1,
                source_limit=source_limit,
                research_rounds=2,
                max_followups_per_round=followup_cap,
            )
            collected = result.get("collected") or []
            for item in collected:
                evidence = (item.get("internet_pipeline") or {}).get("evidence") or {}
                rows.append({
                    "task_id": item.get("task_id"),
                    "round": item.get("research_round"),
                    "domain": domain,
                    "entity": entity,
                    "question": item.get("question"),
                    "status": _status(item),
                    "confidence": evidence.get("confidence", 0),
                    "source_families": evidence.get("source_families", 0),
                    "source_family_names": evidence.get("source_family_names", []),
                    "observation_count": evidence.get("observation_count", 0),
                    "conflicts": evidence.get("conflicts", 0),
                    "promoted": bool((item.get("internet_pipeline") or {}).get("promotion", {}).get("promoted")),
                })
        except Exception as exc:
            errors += 1
            rows.append({"task_id": task["task_id"], "status": "ERROR", "error": str(exc)[:300]})

    initial = [r for r in rows if int(r.get("round", 1) or 1) == 1]
    followups = [r for r in rows if int(r.get("round", 1) or 1) > 1]
    verified = sum(r["status"] == "VERIFIED" for r in rows)
    promoted = sum(bool(r.get("promoted")) for r in rows)
    observations = sum(int(r.get("observation_count", 0) or 0) for r in rows)
    conflicts = sum(int(r.get("conflicts", 0) or 0) for r in rows)

    summary = {
        "sample_size": sample_size,
        "research_executions": len(rows),
        "initial_executions": len(initial),
        "followup_executions": len(followups),
        "verified": verified,
        "promoted": promoted,
        "observations": observations,
        "conflicts": conflicts,
        "errors": errors,
        "verified_rate": round(verified / max(1, len(rows)), 4),
        "followup_verified_rate": round(
            sum(r["status"] == "VERIFIED" for r in followups) / max(1, len(followups)), 4
        ),
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    print(json.dumps({"summary": summary, "results": rows}, ensure_ascii=False, indent=2))

    out = ROOT / "data" / "acquisition" / "claim_focused_live_research_benchmark.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"summary": summary, "results": rows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    assert errors == 0, f"Claim-focused live research errors: {errors}"
