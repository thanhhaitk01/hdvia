# IAI capability mapping — initial review

Design metadata only; no runtime permissions. Group-level process associations are proposed, not proof of implementation. Preserve canonical process IDs and eight existing brain owners.

| Region | Target capabilities | Related existing process IDs |
|---|---|---|
| cognition | recognition, language, semantics, context, reasoning, planning | 04, 07, 08, 10 |
| heritage | history, culture, religion, beliefs, people, heritage | 01, 02, 03, 04, 06, 07, 10 |
| environment | geography, boundaries, weather, climate, routing, nature | 04, 06, 08, 09, 10 |
| tourism | journeys, narration, food, festivals, services, risk_alternatives | 01, 03, 07, 08, 09, 10 |
| knowledge | images, audio, video, relationships, memory, research | 01, 02, 03, 05, 06, 07, 24 |
| improvement | learning, evaluation, critique, optimization, recovery, evolution | 07, 10, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28 |

Existing anchors reviewed: hdvia_process_registry.py and intelligence_orchestrator.py. The registry already defines 8 brain owners, 12 ability groups, 28 processes and 10 technology groups. Do not replace them with duplicate engines. Processes 11–17 retain ecosystem and championship responsibilities; all other canonical IDs retain existing ownership.

## Explicit gaps
- Audio/video: model-based capabilities are target-only until verified.
- Weather: tracked weather partial; routing and risk depend on authorized providers and fresh evidence.
- Religion: stable intent exists; coverage and accuracy remain unmeasured.
- Research: shared ledger holds remain effective.
- Evolution/recovery: processes 27/28 are plan-only in the reviewed registry.
- No production or benchmark claims.

Next gate: collect exact baseline latency, cost and held-out accuracy before modifying request routing. No external model calls or deployment authorized by this mapping.
