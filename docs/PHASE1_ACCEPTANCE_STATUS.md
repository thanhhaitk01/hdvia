> Historical branch audit, not a current production acceptance record. The official row-level reconciliation and release readiness gates remain pending.

# HDVIA – Phase 1 acceptance register

Status is evidence-based. A code change or Preview deployment is not equivalent to acceptance of a live-data, device, or operational gate.

| # | Work item | Current evidence | Acceptance status |
|---|---|---|---|
| 1 | Architecture and end-to-end data flow | Legacy 5-collection contract and linked 8-domain Core contract inspected; both persist through `warehouse_records`. Runtime weather/risk inputs are now attached to Journey context as read-only rows with deterministic IDs. | PARTIAL – exact-head regression and live data-flow audit pending |
| 2 | Administrative ID synchronization | Current catalogue has 3,321 units, unique codes and 34 province parents. Commune and destination resolution requires unique identity plus parent context; ambiguous aliases are not guessed. | PARTIAL – full runtime synchronization and production-row audit pending |
| 3 | Automatic links / seeded references | Earlier branch work recorded 98 auto-seeded links; current warehouse seed and lineage contracts are covered by integrity tests. | PARTIAL – current runtime integrity report and CI evidence pending |
| 4 | Legacy/Core bootstrap | Shared helper handles curated and autonomous seed paths. Curated natural keys include place context; autonomous knowledge/experience records use stable IDs only, preserving same-place revisions. Time-series risk and lineage remain independently addressable. | CODE FIXED – CI and production-row reconciliation pending |
| 5 | Duplicate names and aliases | Administrative and destination aliases are indexed by stable IDs. Ambiguous matches require parent context; conflicting context returns no match. | CODE FIXED – broader historical alias audit and CI pending |
| 6 | SQLite fallback | SQLite fallback path has an end-to-end temporary-database test; PostgreSQL URL priority, SQL translation and migration-ledger idempotency tests are included. | CODE PATH COVERED – exact-head CI pending |
| 7 | 3,321 commune catalogue | 3,321 current rows, unique 5-digit codes, 34 parent provinces and expected type distribution; expanded seed tests assert 34 provinces plus 3,321 communes. | DATASET CHECKED – exact-head CI/runtime import confirmation pending |
| 8 | Old/new administrative boundaries | 10,618 third-party CC BY 4.0 candidate links stored by province; 32 rows lack old code, 463 old-code groups have multiple targets, 22 scopes are unknown. Official NSO comparison page exists, but candidate rows have not been individually verified against it. | NOT ACCEPTED – official row-level cross-check required |
| 9 | 5 Legacy stores vs 8 Core domains | Two schema families, 3 overlapping kinds, 10 distinct kind namespaces, one physical runtime table. Shared bootstrap identity tests cover duplicates and revision retention. | PARTIAL – CI and live row-count reconciliation pending |
| 10 | PostgreSQL / Neon audit | Neon environment-variable keys exist for Preview and Production. URL priority and SQL translation are unit-tested. No authenticated live Neon query or production inventory has been performed. | NOT ACCEPTED – live read-only connection and inventory required |
| 11 | Migration, backup, restore and rollback | Versioned `schema_migrations` ledger added for consent/session migration, with idempotency and existing-column tests. | PARTIAL – production backup artifact, isolated restore and rollback drill not performed |
| 12 | PC / Mobile end-to-end testing | Preview deployment is Ready, but no authenticated device test evidence exists. | NOT ACCEPTED |
| 13 | Tour-reference / POI / history-culture source QA | Current seed sources and evidence fields were inspected; no complete route-by-route POI, history/culture, and source verification report exists. | NOT ACCEPTED |
| 14 | Continuous learning, Story Intelligence and Journey AI | Earlier HDVIA 2.1 Self QA passed on SHA `26a648d` (smoke, 100 itineraries, weather/Plan B, 10,000-question stress and answer contract). Latest branch adds runtime weather context and evidence/freshness-aware knowledge health scoring. | PARTIAL – exact-head CI and evidence/answer audit pending |

## Current release gate

- Working branch: `fix/commune-admin-catalog-2026`.
- Latest working SHA at this register update: `95f801e9b413ba9388597be886d30efce0929055`.
- Vercel Preview for that SHA is Ready; this is not Production validation.
- Data Regression and HDVIA 2.1 Self QA for the latest SHA are queued; they are not yet passed.
- PR #57 remains Draft and unmerged.
- No live Neon inventory, production backup/restore, rollback drill, authenticated PC/Mobile acceptance, or full official crosswalk verification is claimed.

## Next execution order

1. Complete Data Regression and HDVIA 2.1 Self QA against the latest code; resolve failures before acceptance.
2. Verify every old/new crosswalk row against the official NSO comparison source using names and codes only; retain legal references separately and do not import descriptive commentary.
3. Run a live, read-only PostgreSQL inventory and reconcile Legacy/Core counts and stable identities.
4. After inventory, prepare a controlled backup, isolated restore and rollback rehearsal.
5. Complete authenticated PC/Mobile and real-route acceptance tests.
6. Reassess all 14 gates together. Keep PR #57 Draft and unmerged until every required evidence gate is met.
