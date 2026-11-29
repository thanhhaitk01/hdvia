# HDVIA Beta 1.25.4.4 — Destination Image Rendering Hardened

Release baseline: `1.25.4.4-world-qa-image-rendering`

Beta 1.22.0 kế thừa Journey/Conversation/Vietnam Knowledge Hardening và bổ sung lớp **Open/Public API Adapter** tách biệt khỏi lõi HDVIA.

## Open/Public providers
- Open-Meteo: weather + geocoding
- OSRM: road routing (opt-in)
- Existing adapters remain available for OSM/Nominatim, Wikipedia, Wikidata, marine, air quality.

## Production safety
- Không hard-code API secrets.
- Timeout có giới hạn.
- Cache TTL cấu hình được.
- Live routing **tắt mặc định** để tránh lạm dụng public OSRM demo server.
- Khi live routing không khả dụng, Journey AI giữ fallback Haversine estimate.

## Environment
See `.env.example` for `HDVIA_OPEN_API_TIMEOUT`, `HDVIA_OPEN_API_CACHE_TTL`, `HDVIA_LIVE_WEATHER`, `HDVIA_LIVE_GEOCODING`, `HDVIA_LIVE_ROUTING`. For routing, `HDVIA_ENABLE_LIVE_ROUTING=true` can override the legacy `HDVIA_LIVE_ROUTING` flag without changing existing deployments.

## Beta 1.22.0 Knowledge Expansion

HDVIA 1.14.8 includes a controlled Knowledge Expansion Engine on top of Journey Data Fusion. It provides:
- 9 knowledge domains: geography, history, culture, people, food, tourism, nature, operations, guide experience.
- Destination coverage scoring and explicit knowledge-gap detection.
- A lightweight destination knowledge graph derived from curated entries.
- Tourist-profile-aware ranking for general, India, Korea and Europe profiles; profiles change presentation priority, not verified facts.
- HDV contribution intake as `CANDIDATE` only; provenance and validation remain required before publication.
- Existing live providers and 7-layer Journey Data Fusion remain intact.

External data is never treated as verified merely because it was retrieved successfully.


## Beta 1.22.0 — Knowledge & Journey Intelligence Upgrade

This release keeps the 1.14.8 seven-layer Data Fusion baseline and adds five hardening layers:
- Knowledge Graph 1.1.0 with explicit verified/external edges.
- Knowledge Quality/Trust scoring with provenance and freshness signals.
- Journey Feasibility output with live routing when enabled and explicit estimate/traffic limitations.
- Explainable Decision Trace linking recommendations to deterministic evidence.
- Expanded Knowledge Expansion integration without auto-publishing external or HDV contributions.

External data remains `CANDIDATE_ONLY` until the validation pipeline promotes it.

## Beta 1.25.4.0-six-layer-data-fusion-qa-hardened — 6 Layer Data Fusion
- Unified Source Registry → Data Acquisition → Entity Resolution → Visual Resolution → Knowledge Governance → Knowledge Warehouse.
- Added verified media warehouse metadata and Openverse fallback.
- Added optional official/local tourism source discovery through Google CSE; discovered pages remain review-gated.
- Added scheduled media acquisition to the existing open-data workflow.
- No UI or module layout changes.

## Beta 1.25.4.0 — QA Hardened
- Runtime/API/image-resolver versions are synchronized.
- Release QA checks stale runtime versions, forbidden build artefacts and bundled secrets.
- UI and module layout remain unchanged.

## Beta 1.25.4.2 — QA + Real-World Hardened
- Added an explicit six-layer fusion contract without UI/module changes.
- Added freshness states: `FRESH`, `AGING`, `STALE`, `UNKNOWN`.
- Added governed promotion guard: external discovery stays `CANDIDATE` until verified.
- Added real-world entity-resolution regression cases for Vietnamese/English landmark aliases.
- Added release QA and artifact cleanup for GitHub-ready packaging.

## Beta 1.25.4.4 — Destination Image Rendering + World Data & Media Acquisition
- Global source discovery and trust ranking across registered open/official sources.
- Multilingual entity aliases and normalized identity keys.
- Media asset provenance, license/attribution and freshness tracking.
- Incremental NEW/UNCHANGED/CHANGED detection and claim conflict detection.
- World Collector packages external knowledge/media as `CANDIDATE` for governance; no auto-publish.
- No UI or module layout changes.


## Beta 1.25.4.4 — Destination Image Rendering
Representative destination images now use verified Wikimedia Commons source metadata before attempting the live image resolver. Live resolution remains the fallback for destinations without a curated image.

## Beta 1.25.6 — Self-Healing Knowledge Loop

- Detects sparse destination knowledge at answer/journey time and identifies missing domains.
- Automatically acquires bounded reference evidence for the missing domains instead of returning an empty/weak answer.
- Topic-aware acquisition for history, culture, food, tourism, nature, people, economy and geography.
- Persists reference evidence in `data/warehouse/smart_knowledge_cache.json` with provenance and `REFERENCE_ONLY` publication policy.
- Existing Journey/Knowledge layers consume the newly acquired reference evidence immediately without changing the UI/module structure.
- External evidence remains reference/candidate data until governed validation promotes it.
- Acquisition is cached and scheduled sync can advance through the target queue instead of repeatedly refreshing only the first destinations.

## Beta 1.25.5 — Smart Knowledge Acquisition

HDVIA now has a bounded Smart Knowledge Acquisition path for sparse/unknown destination cards. It can retrieve reference evidence from Wikidata, Wikipedia VI/EN and OpenStreetMap, and route representative images through the existing verified-image resolver. External evidence is explicitly marked REFERENCE/CANDIDATE and is not silently promoted to verified knowledge. The scheduled open-data workflow refreshes `data/warehouse/smart_knowledge_cache.json` on a bounded target set.


## Beta 1.25.7 — Deep World Research

- Hành Trình AI deep-researches newly encountered points instead of only enriching sparse cards.
- Parallel public-source research across Wikipedia VI/EN, Wikidata, OpenStreetMap, verified image resolution, and optional Google CSE discovery.
- Topic coverage includes geography, history, culture, people/notable figures, food/specialties, tourism, landmarks, nature, economy and festivals.
- First-seen points receive a full reference profile; repeated requests reuse the deep cache.
- External evidence remains REFERENCE/CANDIDATE and is never silently promoted to VERIFIED.
- No UI/module layout changes.


## Beta 1.30.2 – Unified UI
- Unified PC + Mobile visual layer; existing routes and data modules retained.
- Added additive user identity verification groups, role permission matrix, and knowledge visibility/AI-use policy controls.
- Fixed background asset: `static/backgrounds/hdvia-fixed-background.jpg`.


## Beta 1.90.1 — Tourism Depth + Continuous Media Acquisition

This is an additive hardening release built on the 1.90 Intelligence Core baseline.

### Added
- Tourism Depth Engine auditing day/place continuity after Journey analysis.
- Explicit 7-day weather coverage status for every resolved journey point: complete, partial or unknown.
- Continuous representative-image acquisition queue for every resolved point, capped at 3 candidates per point.
- Image governance metadata contract: entity match, source, license, provenance and freshness remain required before VERIFIED use.
- Knowledge-depth coverage across geography, history, culture, people, food, tourism, nature, economy, festivals and operations.
- Operational depth summary linked to existing risk, recommendation and Plan B evidence.
- Safe fallback skeleton when the Journey result unexpectedly contains places but no day records.

### Important
- Existing UI and module layout are unchanged.
- External web/open data remains REFERENCE/CANDIDATE until the existing governance pipeline validates it.
- This layer does not fabricate weather, route, image, festival, village, specialty or administrative facts.


## Beta 1.90.2 — Organic Search & Social Presence
- Added crawlable public information pages under `/thong-tin` without changing the existing UI/module flow.
- Added `/robots.txt` and `/sitemap.xml` covering public destination/province pages.
- Added canonical, Open Graph/Twitter-compatible metadata hooks and JSON-LD for organization, website, tourist destination and breadcrumbs.
- Added `/seo/health` for deployment verification.
- Organic presence is content/data driven; no paid advertising dependency.
- Public pages use existing HDVIA curated data and do not promote unverified external evidence as verified fact.
