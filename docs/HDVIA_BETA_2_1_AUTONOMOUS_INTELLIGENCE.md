# HDVIA BETA 2.1 — Autonomous Intelligence Loop

BETA 2.1 is additive on BETA 2.0. It keeps the approved UI/modules unchanged and adds a continuous learning control loop:

`Discover Entity → Question Brain → Research Brain → Validation Brain → Memory Brain → Knowledge Gap → Priority → Ask again`

## New components
- `question_brain.py`: bounded domain-aware question generation.
- `research_brain.py`: source-backed research task planning.
- `validation_brain.py`: multi-observation validation and conflict detection.
- `memory_brain.py`: versioned claims/tasks with Vercel-safe runtime storage.
- `knowledge_health.py`: coverage, verification, freshness and provenance health.
- `intelligence_orchestrator.py`: central loop coordinator.
- `autonomous_learning_loop.py`: scheduled warehouse scan and research queue generation.

## Safety policy
Unverified claims are never treated as published truth. The existing acquisition, provenance, conflict and warehouse pipeline remains responsible for collection and publication.

## API
`POST /api/hdvia/intelligence/learning-loop` accepts `entities` or `itinerary` and returns generated questions/research tasks.

## Continuous operation
The existing 5-minute Continuous Knowledge & Media workflow now runs the BETA 2.1 question/research brain after the existing learning prioritization step.
