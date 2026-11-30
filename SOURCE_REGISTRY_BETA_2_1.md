# HDVIA BETA 2.1 — Source Registry & API Connector Layer

BETA 2.1 keeps the governed source registry from the existing 6-layer/world-acquisition stack and extends it with tourism-oriented open/public sources.

## Registered sources

- OpenStreetMap / Nominatim — geography, POI, coordinates, services
- OSRM — route, distance, travel time
- Wikidata — Entity, aliases, coordinates, relationships, knowledge
- Wikipedia — history, culture, tourism knowledge
- Wikimedia Commons — verified media candidates
- Openverse — openly licensed media candidates
- Open-Meteo — weather/forecast
- Open-Meteo Air Quality — air quality
- Open-Meteo Marine — marine conditions
- GeoNames — geography enrichment (username required)
- OpenTripMap — tourism POI enrichment (API key required)
- TravelType Open Data — tourism/POI dataset discovery; review license before republication
- UNESCO Open Data — heritage enrichment
- Vietnam tourism/open-data discovery sources — review before republication
- Sunrise-Sunset — astronomy/tourism context

## Governance

Every source has policy, license/attribution, trust, rate-limit and data-type metadata. Retrieval success alone never promotes data to VERIFIED. Existing Entity Resolution, Validation Brain, Knowledge Quality and six-layer fusion remain the authority for publication.

## BETA 2.1 integration

`ResearchBrain.source_plan()` now reads the registry instead of maintaining a separate hard-coded provider list.

`/api/v1/public-api/catalog` exposes the registry.

`/api/v1/public-api/sources?domain=TOURISM` filters sources by research domain.

`/api/v1/public-api/sources/status` reports configured vs credential-required sources without exposing secrets.

`source_research_engine.py` provides a bounded collector over existing public API helpers. It returns observations only; Validation/Memory decide what is stored as knowledge.
