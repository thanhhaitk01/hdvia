# Administrative reference data intake — 05/12/2026

## Purpose and safety boundary

This is a reproducible intake and validation path for administrative reference data. The external dataset is a **candidate reference only**. It is not an official government export, is not loaded into the HDVIA runtime warehouse, and must not be promoted to VERIFIED/PUBLISHED without comparison against the National Statistics Office (NSO) and the underlying legal instruments.

## Sources

- Official NSO administrative comparison: https://danhmuchanhchinh.nso.gov.vn/Doi_Chieu_Moi.aspx
- Official NSO administrative history: https://danhmuchanhchinh.nso.gov.vn/Lich_Su_Moi.aspx
- NSO user guide: https://danhmuchanhchinh.nso.gov.vn/HDSD_DMHC_Web.htm
- Candidate open dataset: https://diachiviet.com/du-lieu-mo/
- Pinned upstream repository snapshot: https://github.com/HuyChuong/vietnam-administrative-units/tree/17bc7dd44aa71b1aff671664c6ccb2bd21ed5e32
- Upstream license: CC BY 4.0. Attribution and the inherited MIT attribution are recorded by the intake script.

The NSO comparison page currently advertises 3,321 items and an Excel export control. The NSO history page says its administrative list is current to 05/12/2026. The community dataset pinned here says its legal-data cutoff is 20/09/2026, so it is not assumed to include every later change.

## Snapshot audit performed

The pinned source files were fetched and checked without importing them into the application database.

| Check | Result |
|---|---:|
| Province records | 34 |
| Unique province codes | 34 |
| Commune/ward/special-zone records | 3,321 |
| Unique commune codes | 3,321 |
| Sum of declared province commune totals | 3,321 |
| Commune records with unknown province code | 0 |
| Legacy-to-current mapping rows | 10,618 |
| Distinct non-empty legacy commune codes | 10,031 |
| Mapping rows without a legacy code | 32 |
| Legacy codes represented by multiple mapping rows | 464 |
| Mapping targets missing from the current commune list | 0 |
| Exact duplicate mapping rows | 0 |
| Mapping rows with non-standard scope notes | 132 |

The dataset has valid internal code relationships for the checks above, but this does not establish official correctness. The mapping deliberately contains many-to-many/partial-area relationships. The 32 rows without a legacy code and 132 non-canonical scope notes require manual/legal-source review. Population figures in the source are proposal figures, not census results.

## Implementation

- `scripts/validate_admin_reference.py` downloads three JSON files from a pinned upstream commit, checks counts, code uniqueness, province totals, mapping targets, duplicate rows, and reports known mapping limitations.
- `--output` writes a snapshot with `dataset_status=CANDIDATE_UNVERIFIED`.
- `tests/test_admin_reference_validator.py` tests the validator, including duplicate codes, wrong province totals, broken mapping targets, one-to-many mapping, and the candidate-only status.
- The script is opt-in and does not write to the HDVIA database or runtime seed.

Run:

```bash
python scripts/validate_admin_reference.py
python scripts/validate_admin_reference.py --output artifacts/administrative_units_2026_candidate.json
python -m unittest tests.test_admin_reference_validator -v
```

## Required next gates

1. Obtain the complete NSO Excel export (both current administrative list and old/new comparison) and preserve the original source file plus retrieval date.
2. Compare all 3,321 current codes/names/types/province parents and province totals against NSO.
3. Compare old-to-new relationships by legal resolution, keeping whole-unit, partial-area, remainder, and unresolved relations distinct.
4. Reconcile the 32 no-old-code rows, 132 non-canonical scope notes, and 16-code difference between the candidate's distinct old-code count and the 10,047 figure in the candidate's cited pre-reorganisation baseline; do not infer missing codes.
5. Build temporal validity records for 2025, changes effective in 2026, and future changes not yet effective. Do not overwrite `data/province_catalog_2025.json`.
6. Only after source reconciliation, prepare a separate dry-run import plan with before/after counts, backup and rollback. No production import or merge is authorized by this document.

## Current status

**Candidate source located and internally validated; official NSO export and legal reconciliation NOT YET VERIFIED; no runtime import; no production migration; PR #55 remains Draft.**
