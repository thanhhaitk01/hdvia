# HDVIA — Tour Reference Discovery & Independent POI Knowledge

## Purpose

Use public tour itineraries from a curated set of 100 Vietnamese travel-company websites only to discover and record the names of tourism places/POIs mentioned in itineraries. The travel-company pages are discovery references, not HDVIA's knowledge source and not content to reproduce.

HDVIA independently researches, verifies, links, and writes its own destination and guide-narration records from suitable primary, official, scholarly, local-authority, and reputable open sources.

## Strict separation of data

1. `tour_reference_observations`: source URL, company/domain, itinerary URL/title, observed place-name string, surrounding itinerary context, retrieval time, content fingerprint, and extraction method. Keep only the minimum excerpt needed to explain the place-name extraction; do not copy full itineraries.
2. `poi_candidates`: normalized candidate name, aliases, suspected entity type, candidate coordinates/admin area when independently established, and links to observation IDs. A tour mention is not proof that a POI exists, is open, officially recognized, or belongs to a particular commune.
3. `poi_entities`: HDVIA-owned canonical entity ID, canonical name, entity type, coordinates/geometry, current administrative containment, historic names, aliases, and evidence lineage.
4. `poi_knowledge_profiles`: independently researched facts and HDVIA-authored narration, with claim-level source citations, dates, confidence, and publication status.

Never copy tour descriptions, day-by-day itinerary text, prices, images, maps, reviews, or distinctive marketing copy into HDVIA. Respect robots.txt, website terms, rate limits, copyright, and applicable data-protection rules. Prefer public pages and structured feeds/sitemaps; do not bypass authentication, paywalls, or technical access controls.

## Discovery workflow

1. Maintain a reviewed registry of 100 distinct travel-company domains. Record company identity, official domain, source-selection rationale, page discovery status, access policy, last checked time, and whether the company is a licensed operator when independently verified. Do not claim an official "top 100" ranking unless a competent authority publishes that exact ranking.
2. Map each domain's public itinerary/tour pages using sitemap and bounded URL discovery. Do not indiscriminately crawl unrelated pages.
3. Extract only itinerary place-name mentions and their minimal context. Store source provenance and observation timestamps.
4. Normalize Vietnamese text, accents, punctuation, common aliases, and spelling variants. Preserve the original observed string.
5. Deduplicate by entity resolution using type, coordinates, locality context, aliases, and evidence. Never merge solely because names match.
6. Resolve collisions among administrative units, POIs, historical names, and attractions with distinct entity types and stable IDs.
7. Treat tour frequency as a discovery/popularity signal only, never as verification or an official ranking.
8. Independently research each candidate through official/local authority records, heritage/park/attraction managers, legal decisions, scholarly references, and reputable open sources.
9. Link a POI to a commune/ward only when supported by official address, coordinates plus authoritative boundaries, or explicit authoritative evidence. Allow multi-commune/spanning POIs and unresolved links.
10. Promote candidates only through existing evidence/governance checks. Candidate observations must never auto-publish knowledge.

## Minimum observation record

- observation_id
- source_company_id and source_domain
- itinerary_url and itinerary_title
- observed_place_name (verbatim)
- itinerary_context (short, minimum necessary)
- observed_at and retrieved_at
- source_page_fingerprint
- extraction_version and status

## Minimum canonical POI record

- poi_id, canonical_name, entity_type
- aliases and historical_names
- latitude/longitude and geometry_status
- admin_unit_ids and containment_evidence
- source_observation_ids (discovery lineage only)
- independent_evidence[] (claim, source, URL/reference, published/checked date)
- verification_status, confidence, last_verified_at
- knowledge_profile_id and publication_status

## Required tests and release criteria

- The same string can resolve to an administrative unit or a POI without record collision.
- A route's tour-page mention creates a candidate observation, not a verified POI.
- Repeated mentions across multiple sites increase discovery frequency but do not increase verification status by themselves.
- Tour itinerary text, pricing, images, and marketing copy are not copied into HDVIA knowledge profiles.
- Each published factual claim has independent evidence and a source timestamp.
- POIs with ambiguous or cross-commune geography remain unresolved/ multi-linked rather than being forced into one commune.
- Deduplication preserves distinct same-name entities in different localities.
- Crawling is bounded, respects access policies, rate limits, and configured cost budgets.
- Coverage dashboard reports domains reviewed, itinerary pages examined, unique place-name observations, candidate POIs, verified POIs, unresolved entities, and communes linked with evidence.

## Operating sequence

Pilot on a small representative set of domains first; validate extraction precision and legal/access boundaries; then expand in controlled batches to 100 domains. Reuse existing HDVIA acquisition, evidence, lineage, and promotion services rather than creating a second knowledge pipeline.


## Implementation boundary — Phase 1 pilot foundation

The first code boundary is tour_reference_discovery.py. It accepts only already-extracted place-name mentions plus minimal page provenance; it does not fetch pages, perform named-entity recognition, or write knowledge records. It emits bounded CANDIDATE_OBSERVATION rows with UNVERIFIED status. It rejects oversized context, limits one page to 200 mentions, ignores unknown payload fields, and deduplicates repeated normalized names only within the same itinerary URL. The same place name on a different itinerary remains a separate observation.

This is a safe observation-record foundation, not a completed crawler, 100-domain registry, POI canonical registry, or independent research pipeline. The next integration must connect a policy-compliant page extractor to this boundary and persist observations through the existing lineage/governance architecture without sending tour text to candidate_from_web().
