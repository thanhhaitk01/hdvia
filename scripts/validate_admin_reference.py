#!/usr/bin/env python3
"""Fetch and validate a pinned, non-official Vietnam administrative reference snapshot.

This tool is QA-only. It never imports data into HDVIA runtime stores and never
marks candidate records VERIFIED/PUBLISHED. Official NSO/legal sources prevail.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
import urllib.error
import time
from pathlib import Path
from typing import Any

UPSTREAM_COMMIT = "17bc7dd44aa71b1aff671664c6ccb2bd21ed5e32"
UPSTREAM_BASE = (
    "https://raw.githubusercontent.com/HuyChuong/"
    f"vietnam-administrative-units/{UPSTREAM_COMMIT}/data/"
)
SOURCE_URL = "https://diachiviet.com/du-lieu-mo/"
ATTRIBUTION = (
    "Nguồn: Địa Chỉ Việt (diachiviet.com), dữ liệu mở đơn vị hành chính, "
    "CC BY 4.0 - https://diachiviet.com/du-lieu-mo/. "
    "Danh mục trước 01/07/2025 có sử dụng "
    "thanglequoc/vietnamese-provinces-database (MIT License, Copyright 2021 Thang Le Quoc)."
)
EXPECTED = {"provinces": 34, "communes": 3321, "legacy_mapping": 10618}


def _download(name: str) -> dict[str, Any]:
    request = urllib.request.Request(
        UPSTREAM_BASE + name,
        headers={"User-Agent": "HDVIA-admin-reference-audit/1.0"},
    )
    # Only retry an idempotent QA read of the same pinned GitHub object.
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            if attempt == 2 or error.code not in (502, 503, 504):
                raise
            delay = 2 ** (attempt + 1)
            retry_after = (error.headers or {}).get("Retry-After")
            if retry_after is not None:
                if not retry_after.isdecimal() or len(retry_after) > 2 or int(retry_after) > 15:
                    raise
                delay = max(delay, int(retry_after))
            error.close()
            time.sleep(delay)


def validate_payloads(
    provinces_payload: dict[str, Any],
    communes_payload: dict[str, Any],
    mapping_payload: dict[str, Any],
    expected: dict[str, int] | None = None,
    core_provinces: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    expected = expected or EXPECTED
    provinces = provinces_payload.get("dong", [])
    communes = communes_payload.get("dong", [])
    mappings = mapping_payload.get("dong", [])
    errors: list[str] = []
    warnings: list[str] = []

    def unique_count(rows: list[dict[str, Any]], key: str) -> int:
        return len({str(row.get(key)) for row in rows if row.get(key) not in (None, "")})

    if len(provinces) != expected["provinces"]:
        errors.append(f"province_count:{len(provinces)}!={expected['provinces']}")
    if len(communes) != expected["communes"]:
        errors.append(f"commune_count:{len(communes)}!={expected['communes']}")
    if len(mappings) != expected["legacy_mapping"]:
        errors.append(f"mapping_count:{len(mappings)}!={expected['legacy_mapping']}")

    province_codes = [str(row.get("ma_tinh", "")) for row in provinces]
    commune_codes = [str(row.get("ma_xa", "")) for row in communes]
    if len(set(province_codes)) != len(province_codes) or "" in province_codes:
        errors.append("province_codes_missing_or_duplicate")
    if len(set(commune_codes)) != len(commune_codes) or "" in commune_codes:
        errors.append("commune_codes_missing_or_duplicate")

    province_by_code = {str(row.get("ma_tinh")): row for row in provinces}
    commune_by_code = {str(row.get("ma_xa")): row for row in communes}
    actual_by_province: dict[str, int] = {}
    for row in communes:
        parent = str(row.get("ma_tinh", ""))
        actual_by_province[parent] = actual_by_province.get(parent, 0) + 1
        if parent not in province_by_code:
            errors.append(f"unknown_province:{row.get('ma_xa')}:{parent}")
    for row in provinces:
        code = str(row.get("ma_tinh", ""))
        declared = row.get("so_don_vi_cap_xa")
        actual = actual_by_province.get(code, 0)
        if declared is not None and int(declared) != actual:
            errors.append(f"province_total_mismatch:{code}:{declared}!={actual}")

    missing_new_refs = [
        row for row in mappings
        if str(row.get("ma_xa_moi", "")) not in commune_by_code
    ]
    if missing_new_refs:
        errors.append(f"mapping_targets_missing:{len(missing_new_refs)}")

    old_codes = [str(row.get("ma_xa_cu", "")) for row in mappings]
    distinct_old_codes = len({code for code in old_codes if code})
    rows_without_old_code = sum(1 for code in old_codes if not code)
    if rows_without_old_code:
        warnings.append(f"mapping_rows_without_old_code:{rows_without_old_code}")
    if distinct_old_codes < 10000:
        warnings.append(f"distinct_old_codes_below_10000:{distinct_old_codes}")

    scope_categories: dict[str, int] = {}
    missing_old_code_by_scope: dict[str, int] = {}
    old_code_targets: dict[str, set[str]] = {}
    for row in mappings:
        scope = str(row.get("pham_vi", "")).strip().casefold()
        if scope == "toàn bộ":
            category = "WHOLE"
        elif scope == "một phần":
            category = "PARTIAL"
        elif scope == "phần còn lại":
            category = "REMAINDER"
        elif scope.startswith("phần còn lại sau khi sáp nhập vào"):
            category = "REMAINDER_WITH_TARGETS"
        elif scope.startswith("đến "):
            category = "TEMPORAL_REFERENCE"
        elif scope.startswith("do "):
            category = "ADMINISTRATIVE_NOTE"
        elif scope.startswith("bao gồm"):
            category = "GEOGRAPHIC_NOTE"
        else:
            category = "MANUAL_REVIEW"
        scope_categories[category] = scope_categories.get(category, 0) + 1
        old_code = str(row.get("ma_xa_cu", "")).strip()
        new_code = str(row.get("ma_xa_moi", "")).strip()
        if not old_code:
            missing_old_code_by_scope[category] = missing_old_code_by_scope.get(category, 0) + 1
        else:
            old_code_targets.setdefault(old_code, set()).add(new_code)

    unusual_scope = [
        row for row in mappings
        if str(row.get("pham_vi", "")).strip() not in {"toàn bộ", "một phần", "phần còn lại"}
    ]
    partial_rows = [
        row for row in mappings
        if "một phần" in str(row.get("pham_vi", ""))
        or "phần còn lại" in str(row.get("pham_vi", ""))
    ]
    multi_target_codes = {code: targets for code, targets in old_code_targets.items() if len(targets) > 1}
    rows_for_multi_target_codes = sum(
        1 for row in mappings
        if str(row.get("ma_xa_cu", "")).strip() in multi_target_codes
    )
    max_targets_per_old_code = max((len(targets) for targets in old_code_targets.values()), default=0)
    exact_rows = {
        tuple(str(row.get(k, "")) for k in (
            "ma_xa_cu", "ma_xa_moi", "pham_vi", "ten_xa_cu", "ten_xa_moi"
        ))
        for row in mappings
    }
    duplicate_exact_rows = len(mappings) - len(exact_rows)
    if duplicate_exact_rows:
        errors.append(f"duplicate_exact_mapping_rows:{duplicate_exact_rows}")
    if unusual_scope:
        warnings.append(f"mapping_rows_need_manual_scope_review:{len(unusual_scope)}")

    source_dates = {
        str(payload.get("du_lieu_den", ""))
        for payload in (provinces_payload, communes_payload, mapping_payload)
    }
    if len(source_dates) != 1 or "" in source_dates:
        warnings.append("source_effective_dates_not_consistent")
    licenses = {
        str(payload.get("giay_phep", ""))
        for payload in (provinces_payload, communes_payload, mapping_payload)
    }
    if licenses != {"CC BY 4.0"}:
        warnings.append("license_metadata_not_consistent")

    core_drift: list[dict[str, Any]] = []
    if core_provinces is not None:
        core_by_code = {str(row.get("code", "")): row for row in core_provinces}
        for source_row in provinces:
            code = str(source_row.get("ma_tinh", ""))
            core_row = core_by_code.get(code)
            if core_row is None:
                core_drift.append({
                    "code": code,
                    "change": "MISSING_IN_CORE",
                    "source_name": source_row.get("ten_day_du"),
                })
                continue
            source_name = str(source_row.get("ten_day_du", "")).strip()
            core_name = str(core_row.get("name", "")).strip()
            source_type = str(source_row.get("loai", "")).strip().casefold()
            core_type = str(core_row.get("type", "")).strip().casefold()
            if source_name != core_name or source_type != core_type:
                core_drift.append({
                    "code": code,
                    "source_name": source_name,
                    "core_name": core_name,
                    "source_type": source_type,
                    "core_type": core_type,
                })
        if core_drift:
            warnings.append(f"core_province_drift:{len(core_drift)}")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "provinces": len(provinces),
            "unique_province_codes": unique_count(provinces, "ma_tinh"),
            "communes": len(communes),
            "unique_commune_codes": unique_count(communes, "ma_xa"),
            "legacy_mapping_rows": len(mappings),
            "distinct_nonempty_old_commune_codes": distinct_old_codes,
            "mapping_rows_without_old_code": rows_without_old_code,
            "mapping_rows_with_partial_or_remainder_scope": len(partial_rows),
            "mapping_rows_with_nonstandard_scope_note": len(unusual_scope),
            "mapping_scope_categories": scope_categories,
            "mapping_rows_without_old_code_by_scope_category": missing_old_code_by_scope,
            "old_codes_with_multiple_new_targets": len(multi_target_codes),
            "rows_for_old_codes_with_multiple_new_targets": rows_for_multi_target_codes,
            "max_new_targets_per_old_code": max_targets_per_old_code,
            "duplicate_exact_mapping_rows": duplicate_exact_rows,
            "mapping_targets_missing": len(missing_new_refs),
            "core_province_drift": len(core_drift),
        },
        "core_province_drift_records": core_drift,
        "source_effective_date": next(iter(source_dates)) if len(source_dates) == 1 else None,
        "source_license": next(iter(licenses)) if len(licenses) == 1 else None,
    }


def _project_fields(rows: list[dict[str, Any]], fields: tuple[str, ...]) -> list[dict[str, Any]]:
    """Keep only administrative names, identifiers, types and mapping scope."""
    return [{field: row.get(field, "") for field in fields} for row in rows]


def build_candidate(
    provinces_payload: dict[str, Any],
    communes_payload: dict[str, Any],
    mapping_payload: dict[str, Any],
    report: dict[str, Any],
) -> dict[str, Any]:
    return {
        "metadata": {
            "dataset_status": "CANDIDATE_UNVERIFIED",
            "purpose": "Reference snapshot for reconciliation only; not a production seed.",
            "source_name": "Địa Chỉ Việt — Dữ liệu mở đơn vị hành chính",
            "source_url": SOURCE_URL,
            "upstream_repository": "https://github.com/HuyChuong/vietnam-administrative-units",
            "upstream_commit": UPSTREAM_COMMIT,
            "data_effective_through": report["source_effective_date"],
            "license": report["source_license"],
            "attribution": ATTRIBUTION,
            "official_validation_required": True,
            "validation_report": report,
            "known_limitations": [
                "Not an official government export; verify against NSO and legal instruments.",
                "Old-to-new mapping includes partial-area relations and rows without old administrative codes.",
                "Population figures are proposal figures, not census results.",
                "Source snapshot may lag the current NSO administrative-history site.",
            ],
        },
        "provinces": _project_fields(
            provinces_payload.get("dong", []),
            ("ma_tinh", "ten_day_du", "loai"),
        ),
        "communes": _project_fields(
            communes_payload.get("dong", []),
            ("ma_xa", "ten", "loai", "ma_tinh", "ten_tinh"),
        ),
        "legacy_mapping": _project_fields(
            mapping_payload.get("dong", []),
            ("ma_xa_cu", "ten_xa_cu", "quan_huyen_cu", "tinh_cu",
             "ma_xa_moi", "ten_xa_moi", "ma_tinh", "ten_tinh",
             "pham_vi", "ten_danh_muc_cu"),
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", help="Optional path to write the candidate JSON snapshot.")
    args = parser.parse_args()
    payloads = [_download(name) for name in ("tinh.json", "xa.json", "xa-cu-moi.json")]
    seed_path = Path(__file__).resolve().parents[1] / "data" / "warehouse" / "seed_v2.json"
    core_provinces = json.loads(seed_path.read_text(encoding="utf-8")).get("administrative", [])
    report = validate_payloads(*payloads, core_provinces=core_provinces)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["ok"]:
        return 1
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(build_candidate(*payloads, report), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        print(f"Candidate snapshot written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
