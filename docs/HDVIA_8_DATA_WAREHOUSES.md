# HDVIA – Data Warehouse Architecture and Phase 1 Reconciliation

## Linked Core: 8 domains

The 8-domain Data Core is additive to the existing Legacy warehouse. It provides stable IDs and explicit references; the bridge resolves context for Journey AI without duplicating the source records.

1. `administrative` – administrative master data and effective-date references.
2. `destinations` – destinations linked to administrative units.
3. `knowledge` – destination knowledge and guide narration.
4. `experiences` – reviewed guide experience.
5. `weather_risk` – weather observations, warnings, risks and Plan B.
6. `journeys` – itinerary and operational journey data.
7. `market` – market segments and demand signals.
8. `lineage` – source, provenance, version, confidence, license and review state.

Learning flow: CANDIDATE -> VALIDATED -> REVIEWED -> PUBLISHED. Automated collectors may propose records; they do not publish directly.

## Administrative crosswalk candidates

`data/warehouse/admin_crosswalk_candidates/` contains a candidate old-to-current commune mapping split by current province. It retains administrative names, codes, old district/province context and a normalized scope enum; it excludes free-form source descriptions.

- 10,618 mapping rows across 34 current provinces.
- 32 rows have no old administrative code in the upstream reference.
- 463 old-code groups have more than one target; these cannot be resolved by name alone.
- 22 rows have an unclassified scope.
- Every new target code exists in the current 3,321-unit catalogue.

This is a third-party CC BY 4.0 reference dataset, not an official row-level confirmation. The official National Statistics Office comparison interface is available at https://danhmuchanhchinh.nso.gov.vn/Doi_Chieu_Moi.aspx. Candidate rows must remain non-authoritative and must not drive automatic address conversion until individually verified against the official comparison data and relevant resolutions.

## Legacy/Core reconciliation

The repository has two logical schema families, not thirteen independent physical databases:

- Legacy: 5 collections – `destinations`, `knowledge`, `guide_scripts`, `experiences`, `media`.
- Core: 8 domains – `administrative`, `destinations`, `knowledge`, `experiences`, `weather_risk`, `journeys`, `market`, `lineage`.
- Three names overlap: `destinations`, `knowledge`, `experiences`. The union is 10 distinct logical kind names.
- Both families persist through the same runtime `warehouse_records` table, distinguished by `kind`. The Core bridge reads this table; it is not a separate database.

### Duplicate-bootstrap root cause and fix

The original root cause was inconsistent identity contracts between the seed paths: for example, Legacy destinations used `slug` while Core destinations used `destination_id`; Legacy knowledge did not always have a stable ID while Core knowledge used `knowledge_id`.

The shared bootstrap helper now supports alternative identity groups:
- Curated seed rows use stable IDs where present and contextual natural keys such as `(title, place)` only where needed to reconcile a Legacy/Core overlap.
- Autonomous learning rows use their stable IDs only. They may contain distinct content revisions with the same title and place, so title/place alone must not collapse them.
- Time-series weather/risk and lineage/event records are keyed by their own stable IDs; they are not deduplicated by location or parent record.
- Existing curated records are not overwritten. The first existing row remains the retained record when a duplicate identity is encountered.

Current autonomous seed audit:
- 127 Legacy knowledge candidates and 127 Core knowledge candidates share the same stable-ID set across the two representations.
- The Legacy knowledge set contains 18 title/place clusters with 24 additional records; content variants are not byte-identical. They are retained under distinct stable IDs pending content-level review rather than silently discarded.
- 14 Legacy media records are present in the autonomous seed.

Regression tests cover stable-ID idempotency, Legacy/Core destination overlap, same-title records at different places, and same-title/same-place autonomous revisions with distinct IDs.

This is a code-level bootstrap reconciliation, not proof that every existing production row has been deduplicated or migrated without loss. A live database inventory and row-level comparison remain required before accepting the Legacy/Core migration gate.
