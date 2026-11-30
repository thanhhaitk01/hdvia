# HDVIA BETA 2.1 — API Source Mesh Integration

## Closed-loop flow

Question Brain → Research Brain → Source Registry → Source Research Engine → Validation Brain → Memory Brain → Knowledge Gap → Research tiếp.

## Runtime execution

`autonomous_learning_loop.py` now executes a bounded research cycle after queue generation.

- `HDVIA_RESEARCH_EXECUTION_CAP`: default 12 tasks/run.
- `HDVIA_RESEARCH_SOURCE_LIMIT`: default 5 sources/task.
- Observations are collected only from registered connectors.
- Validation decides whether an observation is VERIFIED or CANDIDATE.
- Memory stores the selected claim with source, confidence and status.
- Unverified claims are not promoted to verified knowledge.

## Registered source families

Geography/POI: Open-Meteo Geocoding, OpenStreetMap/Nominatim, OSRM, GeoNames, OpenTripMap, TravelType.

Knowledge/history/culture: Wikipedia, Wikidata, UNESCO, official tourism/open-data discovery sources.

Media: Wikimedia Commons, Openverse.

Weather/safety: Open-Meteo weather, air quality, marine, sunrise/sunset.

## Deployment safety

Runtime mutable state uses `/tmp/hdvia` when `VERCEL=1` or `HDVIA_RUNTIME_ROOT` is supplied. Persistent warehouse updates are performed by GitHub Actions.
