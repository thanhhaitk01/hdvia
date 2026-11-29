# HDVIA BETA 2.0 — Patch History / Consolidated Release

This release is built from the latest GitHub-ready BETA 2.0 baseline available in the working set and includes the Journey/Weather/Routing fixes captured during the current session.

## Consolidated fixes retained from the baseline
- Vercel-safe runtime state handling for components that require writable runtime storage.
- Continuous Knowledge & Media Learning workflow with scheduled execution and GitHub write permission.
- Smart knowledge acquisition/provider normalization and fallback handling.
- Continuous knowledge/media warehouse synchronization, fingerprinting, lineage and self-QA pipeline.
- Entity resolution / knowledge / media acquisition foundations.

## Current-session fixes included
- Added Thái Nguyên to the Journey place coordinate cache.
- Journey place detection now attempts live geocoding when a recognized place has no stored coordinates.
- Weather adapter now guards against missing coordinates before calling live weather.
- Live routing is enabled by default for Journey routing when the provider is available.
- Journey route output no longer fabricates a multi-stop route as 0 km / 0 minutes when coordinates are missing.
- Journey UI wording changed from "buffer" to Vietnamese "thời gian nghỉ dự kiến" while preserving the technical variable `recommended_buffer_minutes`.

## Verification target
The release must be re-tested after deployment with:
1. Thái Nguyên — coordinate resolution + 7-day weather.
2. Đà Nẵng → Hội An → Huế — multi-stop route distance/time + 7-day weather.
3. Continuous Knowledge & Media Learning — collect → verify → warehouse → learning → self-QA.

## Important boundary
Runtime geocoding can supply coordinates for an unlisted place during a Journey request. Persisting those newly discovered coordinates back into the committed warehouse requires a separate write/commit step; this release does not silently overwrite the canonical catalog at request time.

## 2026-11-29 — Autonomous Coordinate & Place Geolocation
- Added `coordinate_acquisition.py` to discover missing coordinates from canonical destination/knowledge/acquisition records.
- Uses Open-Meteo Geocoding with OpenStreetMap/Nominatim validation when available.
- Persists coordinates, source, confidence, provider agreement and update time in `data/warehouse/coordinate_index.json`.
- Curated coordinates are preserved by default; refresh requires explicit `HDVIA_COORDINATE_REFRESH_CURATED=1`.
- Journey Engine reads the persistent coordinate index before making new live geocoding calls.
- Continuous-learning workflow now refreshes canonical coordinates before external knowledge collection.

## 2026-11-29 — Entity Alias → Canonical Display Dedup
- Added a bounded tourism alias registry so multiple Vietnamese/English names resolve to one canonical entity/display name.
- Applied entity-first deduplication before Journey Weather/Routing and before Journey UI rendering.
- Preserved distinct POIs instead of using broad coordinate proximity as an unsafe merge rule.
- Added canonical handling for Bà Nà Hills, Hội An, Chùa Cầu Hội An, Phong Nha - Kẻ Bàng, Mỹ Sơn, Đà Nẵng, Huế and related aliases.
- Existing UI/module contract unchanged.

## 2026-11-29 — Vercel runtime filesystem hardening
- Fixed `hdvia2_intelligence.py` so runtime provenance and entity-registry writes use a writable runtime root (`/tmp/hdvia` on Vercel) instead of `/var/task/data/...`.
- Repository warehouse data remains the source of truth for initial entity loading.
- Hardened the continuous knowledge/media workflow so `data/lineage` is added only when the directory exists.
- Regression suite: 15 tests passed.
