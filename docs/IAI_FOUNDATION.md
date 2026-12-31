# Independent Adaptive Intelligence — foundation proposal

Status: design only; no runtime activation or release authorization.

## Architecture
One logical core, shared versioned knowledge, capability routing, independent evaluation. Reuse the existing orchestrator, engines and process registry rather than duplicate them. Seven layers: perception, core, adaptive routing, specialist capabilities, memory, scheduling, evaluation/evolution. Workers support the core; they do not independently publish claims.

## Capability inventory (target, not acceptance)
- Cognition: recognition, language, semantics, context, reasoning, planning.
- Heritage: history, culture, religion, beliefs, people, heritage.
- Environment: geography, boundaries, weather, climate, routing, nature.
- Tourism: journeys, narration, food, festivals, services, risk/alternatives.
- Knowledge: images, audio, video, relationships, memory, research.
- Improvement: learning, evaluation, critique, optimization, recovery, evolution.

## Implementation order
1. Inventory existing modules and map all 28 canonical process IDs without renumbering. Distinguish implemented, partial and held capabilities.
2. Measure baseline using fixed datasets and identical resource limits.
3. Extend existing request routing with bounded capability selection and evidence-aware escalation; preserve provider permissions and existing stop gates.
4. Improve entity, temporal and spatial retrieval using existing storage; keep provenance and version history.
5. Add bounded scheduling and deduplication only where absent; prioritize interactive workloads.
6. Evaluate independently on held-out cases, including weather, routes and religion. Preserve uncertainty and freshness. No automatic promotion of unverified claims.

## Acceptance
Compare baseline and candidate on identical inputs: accuracy, evidence support, false verification, p50/p95 latency, compute and database cost per task, duplicate work, regression, coverage and recovery. Targets: accuracy >95% on independent evaluation, zero false verification in acceptance sample, no new critical regressions, no required external model API. Performance targets are hypotheses, not measured results. No new paid services, production changes, permission changes or automatic code deployment. Existing holds remain effective. Model-free language generation has limitations; do not claim neural-model parity.
