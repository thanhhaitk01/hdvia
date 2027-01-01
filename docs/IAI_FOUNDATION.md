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

## Implementation checkpoint, 2027-01-01

The sections above record the initial design. The integration candidate uses
the existing request orchestrator and the following concrete path.

| Layer | Runtime or offline boundary |
| --- | --- |
| Perception | The conversation adapter obtains subjects, intents and explicit tour markers once. |
| Core | The orchestrator builds a single request policy, including a fallback when contextual planning fails. |
| Adaptive routing | The HTTP adapter consumes the same decision. The local IAI review records bounded capabilities and freshness requirements. |
| Specialists | Destination, heritage and travel handlers retain their own evidence and provider checks. Consecutive road legs share a time budget. |
| Memory | Reviewed answers use existing identity, revision and citation checks. A local training file has no publishing authority. |
| Scheduling | The canonical registry owns all 28 IDs. The offline pilot checks resources before training. |
| Evaluation | Existing cognitive control, improvement review and independent grading stay in place. No automatic promotion occurs. |

The inventory in iai_core.py maps six regions and 36 proposed capabilities.
It does not certify coverage. IDs 11 through 17 keep their separate product
responsibilities. IDs 27 and 28 remain planning functions. A request review
does not start any background job. See hdvia_neural/README.md for the small
six-output classifier, CPU demonstration and limits. Model weights and training
files stay outside web deployments. Live weather, route freshness, long-form
narration, broad knowledge coverage and GPU cost require separate evaluation.
