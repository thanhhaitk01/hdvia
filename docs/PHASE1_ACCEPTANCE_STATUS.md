# HDVIA – Phase 1 acceptance register

Status is evidence-based. A code change or Preview deployment is not equivalent to acceptance of a live-data, device, or operational gate.

| # | Work item | Current evidence | Acceptance status |
|---|---|---|---|
| 1 | Architecture and end-to-end data flow | Legacy 5-collection contract and linked 8-domain Core contract inspected; both persist through `warehouse_records`. Bootstrap identity mismatch identified and corrected in code. | PARTIAL – regression runs pending; live data-flow audit remains |
| 2 | Administrative ID synchronization | Current catalogue has 3,321 units, unique codes and 34 province parents; resolution requires province context for ambiguous names. | PARTIAL – full runtime synchronization not yet proven |
| 3 | Automatic links / seeded references | Earlier branch work records 98 auto-seeded links. | PARTIAL – requires current warehouse integrity audit |
| 4 | Legacy/Core bootstrap | Shared helper now handles initial curated and autonomous seed paths. Stable IDs are preferred; title-based natural keys include place context; time-series risk and lineage records use their own stable IDs. Tests cover repeat imports, duplicate Hội An destination, and same title at different places. | CODE FIXED – CI pending; production-row reconciliation pending |
| 5 | Duplicate names and aliases | Name collisions are not resolved by name alone; parent province context is required. | PARTIAL – broader alias collision audit pending |
| 6 | SQLite fallback | SQLite remains fallback when no PostgreSQL URL is configured; PostgreSQL SQL translation tests added. | CODE PATH COVERED – CI pending; runtime fallback test pending |
| 7 | 3,321 commune catalogue | 3,321 current rows, unique 5-digit codes, 34 parent provinces, expected type distribution. | DATASET CHECKED – CI/runtime import confirmation pending |
| 8 | Old/new administrative boundaries | 10,618 third-party CC BY 4.0 candidate links stored by province; 32 rows lack old code, 463 old-code groups have multiple targets, 22 scopes are unknown. Official NSO comparison page exists, but candidate rows have not been individually verified against it. | NOT ACCEPTED – official row-level cross-check required |
| 9 | 5 Legacy stores vs 8 Core domains | Two schema families, 3 overlapping kinds, 10 distinct kind namespaces, one physical runtime table. Shared identity aliases added to prevent duplicate bootstrap rows. | PARTIAL – CI and live row-count reconciliation pending |
| 10 | PostgreSQL / Neon audit | URL priority and SQL translation covered by new unit tests. No authenticated live Neon query or production inventory performed. | NOT ACCEPTED – live connection and inventory required |
| 11 | Migration, backup, restore and rollback | Versioned `schema_migrations` ledger added for the legacy consent/session migration. | PARTIAL – backup artifact, isolated restore and rollback drill not performed |
| 12 | PC / Mobile end-to-end testing | No authenticated device test evidence in this branch work. | NOT ACCEPTED |
| 13 | Tour-reference / POI / history-culture source QA | Existing journey and knowledge modules are present; no full route-by-route source validation evidence recorded here. | NOT ACCEPTED |
| 14 | Continuous learning, Story Intelligence and Journey AI | Earlier 2.1 QA passed initial smoke, 100 itineraries and weather-risk/Plan B regression; latest 10,000-question stress and answer-contract workflow remains queued. | PARTIAL – latest CI and evidence/answer audit pending |

## Current release gate

- Latest working branch: `fix/commune-admin-catalog-2026`.
- Latest changes remain in Draft PR #57; not merged.
- Vercel Preview for the current branch commit was Ready; this is not Production validation.
- Latest CI runs were queued for the preceding branch head; the newest contextual-identity commit still needs its own completed regression evidence. Do not mark tests complete until the exact head SHA has successful workflow conclusions.
- No live Neon data access, production backup/restore, rollback drill, or authenticated PC/Mobile acceptance is claimed.

## Next execution order

1. Run Data Regression and HDVIA 2.1 Self QA against the exact latest branch SHA; resolve any failures before further changes.
2. Verify every old/new crosswalk row against the official NSO comparison source using names and codes only; retain legal references separately and never import descriptive commentary.
3. Run a live, read-only PostgreSQL inventory and reconcile Legacy/Core counts and stable identities.
4. Only after the inventory, prepare a controlled backup, isolated restore, and rollback rehearsal.
5. Complete authenticated PC/Mobile and real-route acceptance tests.
6. Reassess all 14 gates together; keep PR #57 Draft and unmerged until the evidence is complete.
