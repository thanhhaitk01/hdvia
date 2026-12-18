# HDVIA 1.0 — frozen acceptance work register (14 December 2026)

Baseline: `1cdc6eaf5ea9597c08721457aa3a06ea74e3dce9`. Approved scope recorded in PR #62 comment 7686679421. This register is not release approval. No feature expansion, new paid services, main merge, or deployment. Changes require root-cause evidence and a regression check. All acceptance evidence must identify the tested SHA, environment, result, and remaining gaps.

## Baseline evidence
- 14/14 pull-request workflows passed; complete-regression skipped in performance run 49205500854.
- Self-QA job 151372749472: 223/300, 77 held (CURRENT 8, SAFETY 12, MEDIA 17, ARCHITECTURE 8, FESTIVAL 8, ROUTE 8, SERVICE 16). Report SHA256 1d79dcd1b32bc36688ae78ba485411165d3f736fd7a3ccb0e454e69c23bd95eb. Routing 8/8 PROVIDER_DISABLED; not proof of missing roads. No technical gate failures; release locked.
- National diagnostic: 10,404 cells, 10,394 research leads and 10 exact-claim review cells; isolated inventory only, not a production database census.
- Quick incident policy step passed; no actual intake, notification or system-error capture acceptance.

## Work register
| ID | Deliverable | Evidence required to close |
|---|---|---|
| R01 | Full Python regression on the candidate | JUnit results and 28-capability evidence, SHA-bound; classify failures, skips and errors; repair and retest |
| R02 | Actual knowledge inventory | Read-only authorized snapshot grouped by exact entity, facet, source, revision and evidence status; distinguish isolated seeds from live DB |
| R03 | Knowledge and applied reasoning | Review 8 architecture holds, 33 cross-focus groups and remaining review tasks, with claim-specific source evidence; independent holdout queries across regions; no canned-answer scoring |
| R04 | Media | Resolve 17 holds with exact subject, rights, source and visual review |
| R05 | Current travel data | Resolve 16 service, 8 current, 8 festival cases with dated authoritative source and scope; never invent opening, price, schedule or status |
| R06 | Position and routing | Correct identity, entrance, parking/pickup, endpoint direction, vehicle feasibility; one verified suitable road is acceptable, one returned route is not proof of uniqueness; keep live/estimate distinct |
| R07 | Map selection | External provider preferred if verified suitable; use test matrix below; no activation before approval |
| R08 | Community and system alerts | Official hazard priority; 12 safety holds; authenticated intake with CSRF, idempotency and atomic quota; expiry != clearance; private technical error queue; route matching and notifications; verify end-to-end |
| R09 | Real-world integration | PC/mobile, DB/auth/RBAC, performance, rollback/recovery, pilot evidence on exact candidate; no production mutation in QA |

Dependencies: R01/R02 identify gaps; R03-R08 resolve independently where possible; R09 follows. No artificial increase to 300/300; necessary but not sufficient. Dynamic facts require ongoing maintenance rather than an infinite pre-release research target. Review tasks overlap formal cases; do not add counts as distinct defects.

## Map acceptance matrix (pre-purchase, no API calls authorized by this document)
Evaluate VIETMAP, Goong, Map4D and the existing reviewed local bundle as a fallback, not as an assumed preferred provider. Preserve fail-closed behavior in map_release.py and map_tile_release.py: no automatic fallback to an unapproved basemap.
- Mandatory sovereignty and licensing: manually inspect actual rendered maps at multiple zooms and on PC/mobile, including Hoàng Sa, Trường Sa, Biển Đông and national boundaries; record provider version, date, screenshots, reviewer. Inspect current commercial terms, attribution, caching and data retention rights; reject if any mandatory criterion fails.
- Coverage: fixed sample spanning all 34 current provinces/cities; include urban/rural/mountain/island points, name collisions, renamed administrative units, entrances, parking and terminals. Use independently verified references, distinguish representative coordinates from navigable entrances; measure correct identity and distance error by feature type.
- Routing: one road, multiple roads, unknown road access, vehicle restrictions, no routing result, stale data and service outage; do not treat car routing as coach access or live traffic.
- Performance and budget: record cold/warm p50/p95 and failure rate on mobile/desktop; estimate charges from actual billed units and workload, confirm terms/limits before any spending. No assumption of permanent free tier.
- Privacy: user-triggered location only with permission; no background tracking. HDVIA owns permitted tourism knowledge/incident overlays, not copied third-party map data.
- Decision: record PASS/FAIL/UNKNOWN for each criterion and compare candidates on identical samples; UNKNOWN cannot pass sovereignty, commercial license, or access safety. No provider selected or activated yet.

## First execution
Use the existing one-shot push trigger with exact commit message `QA launch one full regression of the approved 1.0 candidate`. This docs-only change freezes scope without changing executable code. The full regression is isolated, with live providers disabled and no production credentials. Its result is not internet or pilot acceptance. Avoid repeat runs until the first result is inspected.
