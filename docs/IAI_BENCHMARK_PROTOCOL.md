# IAI baseline and paired evaluation protocol

Status: measurement plan only; no measurements collected. Reuse qa/performance_probe.py and hdvia_evolution_control.py (compare_technology_trial and review_quality_trial); do not create a competing score or release gate.

## Baseline
Pin exact baseline and candidate commits, dataset digest, runtime versions, resource limits, cache state and repetitions. Run existing isolated performance probe with network blocked and synthetic users. Preserve p50/p95/max, cold/warm timings, outcomes and degraded counts. Local SQLite/Flask results do not represent Neon/Vercel production. Keep existing independent quality suite unchanged and separately report new held-out domain coverage: religion, beliefs, weather, routing, history, narration, multi-intent and ambiguity. Dynamic cases use fixed dated fixtures; live freshness is a separate authorized test.

## Metrics
Report per-domain pass/count, evidence-supported claim/count, false verification count, wrong intent, unresolved cases, p50/p95 latency by request class, CPU time, peak memory, database queries and duplicate task counts. Record cost from actual metered receipts or explicitly labeled estimates; unknown is not zero. No aggregate improvement claim without paired observations. Use existing paired gate receipt schema (sha, suite_digest, cases, passed, critical_failures, p95_ms, cost_microusd); do not substitute missing cost or fabricate measurements. Existing quality receipt guard remains authoritative.

## Targets
Independent accuracy >95%, zero false verification in acceptance sample, no new critical regressions, simple-query p95 improvement >=20%, cost per comparable task improvement >=15%, duplicate work reduction >=50%. These are targets only. Preserve existing stricter no-regression gates and independent review. No external AI calls, new paid services, production writes or deployments. No benchmark execution authorized by this document alone.

## Next implementation
Inspect existing request_route and cognitive_control paths; add only demonstrably missing behavior after baseline evidence. Do not introduce another orchestrator or change canonical process IDs.
