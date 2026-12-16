# HDVIA 1.0 — historical blockers and technical acceptance register

Compared exact `1.0` base c68e6b049860c98c08eb5294e4e3e27717e276b8 against old PR #62 head `5334754ed22a59149f48552622b2f802eb1ca827` (5 commits ahead, none behind before this change). Source of historical release obligations: GitHub issues #59, #63, #64; old Continuous Self-QA run 49730416826. No release approval.

| Blocker | Observed state on clean foundation | Action / required proof |
|---|---|---|
| Research handoff producer exceeds 2 MiB | Old run failed; same constant on new branch | Shared finite 16 MiB bound, preserve full report and digest, add >2 MiB regression and tamper check; verify CI. |
| Legacy national review fixture absent | Test directly opens removed runtime path | Retain old blob under qa/fixtures only, no runtime installation. |
| No branch-specific CI | Push runs on main only; no push CI at clean head | Dedicated bounded 1.0 push CI, disposable PostgreSQL, no deployment or live collection. |
| Prior tasks suppress fresh research | Packaged journals/queues removed; empty genesis method added | Test startup/restart and isolated DB genesis. Old QA checkpoint transition #64 still separate; do not reuse old DB. |
| Freshness/time-sensitive evidence | source_freshness.py requires accessed_at, TTL and separate temporal status | Verify existing freshness contracts; audit every live producer next. No invented timestamps. |
| Scope/intent and identical answers | Existing rotating national diagnostic and exact scope checks retained | Need new clean run, actual answers, independent review; no claim resolved. |
| Research execution/source access | National lane remains WAIT_APPROVED_EXECUTOR, no external calls; old #64 open | Approved isolated executor and source access, end-to-end proof; no grants or bypass. |
| All 28 processes coordinated | vercel_process_routing.py declares 7 shared ledger holds, 5 partial native lanes, 2 plan-only and other event/QA routes | Dependency/receipt matrix and real runtime evidence; not equivalent to all running. |
| Knowledge/media cold-start | Packaged stores emptied; historic ledger intentionally absent, old preflight expects historical data | Separate clean runtime inventory and historical tests, review hard-coded facts and media references. |
| UI/auth, journey, performance, deployment | #59 acceptance still open | Exact-revision integration, permitted PC/mobile and HTTP tests, controlled cost, rollback. |
| Self-QA old QUESTION_GATE | Failing in old run; not rerun on clean foundation | Preserve old release gate; technical QA is not replacement or claim-quality acceptance. |

The new workflow is deliberately limited to technical contracts and temporary test data. It does not establish full regression, live research, deployment readiness, or all 28 processes running. Keep older data inaccessible to runtime; preserve old branch. Do not migrate a live database or change Production. Record CI result from the exact new SHA before claiming any fix validated.


## Consolidated pre-acceptance status (technical baseline 20c7c53, CI 47)

CI 47 completed successfully on the exact baseline: 268 research/sync, 143 offline application/event and 21 disposable PostgreSQL tests, plus 137 subtests. That is 432 technical tests, not a question-quality score. Subsequent commits require their own CI.

| Acceptance domain | Evidence in the clean branch | Remaining before full acceptance |
|---|---|---|
| Version and empty operational stores | Exact version check, empty-seed gates, disposable genesis | Post-test fingerprint and empty-state reconciliation in the new consolidated receipt; physical legacy reference separation |
| Brain responsibilities and handoffs | 8 owners, 11 contracts; selected real request/research/review regressions | Exact interface-level evidence for each handoff |
| Process coordination | 28 canonical routes, 12 groups; bounded recovery and event tests | Individual process observations and independent review; no blanket runtime success |
| Learning loop | Candidate-only and synthetic publication/withdrawal rehearsals in disposable PostgreSQL | Actual source and editorial quality evidence deferred until explicit owner data-phase approval |
| User-facing application | Offline application/event contracts | Full PC/mobile, journey, latency and permitted runtime verification |
| Evolution and recovery | Bounded planning/recovery regressions | Independent clearance, no automatic integration or release |

Data phase remains locked. The consolidated receipt is technical evidence only and does not grant execution, collection, publication, production or deployment rights.
