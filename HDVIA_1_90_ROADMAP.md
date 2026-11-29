# HDVIA 1.90 — Intelligence Core

## Scope
This release consolidates the 1.30-era knowledge, geo-temporal and continuous-learning engines into a deterministic intelligence core behind the existing Journey AI interface.

## Implemented layers
- Reasoning Engine: intent and evidence requirements.
- Adaptive Memory Engine: reusable question/experience patterns.
- Planning Engine: weather/route/constraint-aware plans and backups.
- Decision Engine: ANSWER / RESEARCH / VERIFY / ADJUST_PLAN / SAFETY_FIRST.
- Self-Evaluation Engine: answer-quality boundary.
- Knowledge Gap + Change Detection + Learning Priority remain part of the learning loop.
- Self-improvement loop: OBSERVE → EVALUATE → GAP → PRIORITIZE → RESEARCH → VERIFY → UPDATE → RE-EVALUATE.

## Safety boundary
No engine publishes an unverified fact merely because it is missing. Unknowns, conflicts and weak evidence remain explicit.

## UI
No new visible module is introduced. Existing Journey AI remains the presentation surface.
