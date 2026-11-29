# HDVIA BETA 2.0 — Autonomous Coordinate Engine

HDVIA automatically resolves missing place coordinates and keeps them in a persistent coordinate index.

Flow:
`Place discovered → canonical name → coordinate lookup → Open-Meteo → OSM validation → confidence → coordinate index → Journey/Weather/Routing`

Rules:
- Existing curated coordinates are not overwritten by default.
- Missing coordinates are acquired automatically.
- Two-provider agreement within 25 km is marked HIGH confidence.
- Provider disagreement is retained in the record instead of hidden.
- Every coordinate record carries source, confidence and updated_at.
