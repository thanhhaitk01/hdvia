# HDVIA – 8 Data Warehouses

The 8-domain Data Core is additive to the existing warehouse. Legacy collections remain available for compatibility.

1. administrative – master data hành chính/địa danh, versioned by effective date.
2. destinations – điểm đến, linked by province_code.
3. knowledge – tri thức + nội dung thuyết minh.
4. experiences – kinh nghiệm HDV có kiểm duyệt.
5. weather_risk – thời tiết, cảnh báo, rủi ro, Plan B.
6. journeys – hành trình và dữ liệu vận hành tổng hợp.
7. market – phân khúc, nhu cầu, tín hiệu thị trường.
8. lineage – nguồn, provenance, version, confidence, license, review.

Learning flow: CANDIDATE -> VALIDATED -> REVIEWED -> PUBLISHED. Automated collectors may propose data, but publication remains controlled.


## Administrative crosswalk candidates

`data/warehouse/admin_crosswalk_candidates/` contains a candidate old-to-current commune mapping split by current province. It retains only administrative names, codes, old district/province context, and a normalized scope enum. It intentionally excludes free-form source descriptions.

- 10,618 mapping rows across 34 current provinces.
- 32 rows have no old administrative code in the upstream reference.
- 463 old-code groups map to more than one current unit; these must never be resolved by name alone.
- 22 rows have an unclassified scope.
- Every new target code is present in the current 3,321-unit catalogue.

This is a third-party CC BY 4.0 reference dataset, not an official row-level confirmation. The official NSO comparison interface is the authoritative review surface. Candidate rows must remain non-authoritative and must not drive automatic address conversion until row-level verification against the official comparison table and relevant resolutions is complete.


## Legacy/Core reconciliation – Phase 1

The repository has two schema contracts, not thirteen independent physical databases:

- Legacy contract: 5 collections — `destinations`, `knowledge`, `guide_scripts`, `experiences`, `media`.
- Linked Core contract: 8 domains — `administrative`, `destinations`, `knowledge`, `experiences`, `weather_risk`, `journeys`, `market`, `lineage`.
- The three overlapping kind names are `destinations`, `knowledge`, and `experiences`. The union is 10 distinct kind namespaces.
- Runtime persistence currently stores both families in the shared `warehouse_records` table. Legacy compatibility remains; the eight-domain graph is additive.

The root cause of duplicate logical rows was that seed paths used different ID fields for the same overlapping kinds (for example, legacy `slug` versus Core `destination_id`, and legacy `title` versus Core `knowledge_id`). Bootstrap now routes curated and autonomous seed batches through one idempotent helper that checks shared natural identity aliases for the overlapping kinds. Existing records are not overwritten; first-seen curated content is retained. Regression coverage includes a legacy/Core duplicate destination and repeated seed execution.

This reconciles bootstrap identity handling; it does not yet prove that every historical production row has been deduplicated. A live database inventory and row-level comparison remain required before the Legacy/Core migration gate can be accepted.


## Legacy/Core reconciliation

The runtime has two logical schema families, not thirteen independent physical databases:

- Legacy: 5 logical collections — `destinations`, `knowledge`, `guide_scripts`, `experiences`, `media`.
- Core: 8 logical domains — `administrative`, `destinations`, `knowledge`, `experiences`, `weather_risk`, `journeys`, `market`, `lineage`.
- Three logical names are shared (`destinations`, `knowledge`, `experiences`), leaving 10 distinct logical collection names in the union.
- Both families are persisted in the same `warehouse_records` table, distinguished by the `kind` column. The Core bridge reads this table; it is not a separate database.

The stable ID contract is defined in `data_core.ID_FIELDS`. Each Core schema entry must list that ID in both `required` and `fields`. The `knowledge` schema's stable ID field is `knowledge_id`.

This reconciliation describes the logical architecture. It does not yet certify that every existing production row has been reconciled, deduplicated, or migrated without loss; that requires a live database inventory and row-level comparison.
