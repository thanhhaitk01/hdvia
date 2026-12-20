# HDVIA 1.0 — connection lessons and regression contracts

Historical basis: frozen PR #62, issues #59/#64, CI run 49730416826,
docs/unified_operation_repair_2026_12_15.md and
docs/unified_repair_batch_2026_12_15.md, qa/CLEAN_FOUNDATION_BLOCKERS.md.
Compared with clean branch c58d012d38b969b33de5aacb493df2409d2519c8. No imported operational facts.

| Historical failure / risk | Connection invariant | Existing or added evidence |
|---|---|---|
| Cell ID confused with entity ID; lost facet/parent lineage | Distinct entity/question/task/topic/scope identities; no name-based substitution | research_task_admission and exact scope tests; new CNS routing metadata test |
| Multiple readers of the same input, lost context | Stable request snapshot; no mutation of upstream inputs | new iterator and non-mutation regression in actual build_cycle |
| Duplicate/replayed/conflicting task and old completion skip | Exact identity, deduplication, conflict hold, checkpoint and quality review | test_research_task_admission, memory/completion and sync tests |
| Reference-only source or image license treated as fact/pixel proof | Separate candidate, reviewed evidence, claim, rights and pixel status | test_integrated_intelligence and evidence ledger tests |
| Missing actual access time / stale facts | Preserve provider time; never substitute normalization time; use freshness and valid-time separately | test_internet_acquisition_2_4_1 and freshness suites |
| Research handoff exceeds 2 MiB | Single finite producer/consumer bound and exact report digest; no truncation | national review >2 MiB test |
| Publication without proven downstream consumption | Revisioned event, exact consumer check, durable children before parent ack | existing sync/event tests; live end-to-end still required |
| Restart or shared runtime inherits old checkpoint | Isolated empty store; replay safe; separate historical fixtures | empty genesis and restart tests |
| Held research consumes execution quota / source review not authorized | Scan and execution budgets distinct; preserve holds; do not bypass permission | admission and original review gates; approved worker still outstanding |
| CI green or planner READY mistaken for execution | Explicit actual receipts, independent review, exact revision; no inferred completion | canonical 28 registry, supervision and branch CI |

Changes here address two concrete connection defects: app CNS adapter
previously omitted canonical entity_id, and build_cycle iterated an iterable
twice and repeatedly consumed an existing-question iterable. Routing carries
the upstream ID without verifying it or changing the specialist decision.
The research planner takes a local snapshot before enriching rows. The new
CI suite also exercises earlier existing regression paths. Relationships,
actual specialist dispatch, all data readers and the approved execution
worker still need interface-level proof; do not infer complete integration.
No network, data seed, production database or deployment changes.
