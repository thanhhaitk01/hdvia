# HDVIA BETA 1.30 — Continuous Learning Control Layer

Added three engines:

1. **Knowledge Gap Engine** — detects unanswered/thin answers, low confidence, stale knowledge and low coverage; time-sensitive travel questions receive tighter refresh requirements.
2. **Knowledge Change Detector** — fingerprints normalized observations, detects material changes, and marks stale observations without publishing them.
3. **Learning Priority Engine** — ranks learning work using freshness, user demand, risk, change rate, geographic relevance, source availability and gap severity; weather/traffic/event/opening-hour tasks receive a temporal priority boost.

The continuous worker now orchestrates all three engines and remains **CANDIDATE_ONLY**: external observations are not silently promoted into verified knowledge.
