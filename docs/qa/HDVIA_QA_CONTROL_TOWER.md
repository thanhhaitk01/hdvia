# HDVIA QA Control Tower

> Scope: QA branch only. This document coordinates evidence; it does not certify production readiness.

## Operating rules

1. Trace the failing request through input normalization, entity/place resolution, data lookup, provider adapters, orchestration, response rendering, and user-facing contract before changing code.
2. Record the first broken boundary and the smallest reproducible input. Fix the shared cause, not an individual symptom.
3. Add a regression test at the boundary where the defect originates and retain downstream contract tests.
4. Never weaken assertions, replace real behavior with mocks to obtain a green result, or label deterministic fixtures as field validation.
5. Do not publish unverified destination facts or images. Image Truth remains fail-closed.
6. Keep all changes on `qa/image-truth-fallback-loop`. No merge to `main`, Production deployment, or secret/configuration changes under this QA plan.

## Parallel QA workstreams

| Stream | Scope | Primary evidence | Severity |
|---|---|---|---|
| A — Journey & place resolution | aliases, canonical place, province, itinerary day coverage, route order | route matrix + place-resolution regression | P0/P1 |
| B — Image Truth | entity match, pixel verification, rights gate, fallback/withhold behavior | image truth and media acquisition tests | P0 |
| C — Knowledge & evidence | source provenance, claim support, freshness, confidence, unsupported-claim handling | evidence fusion and user-facing answer contract | P0/P1 |
| D — Weather & Plan B | forecast coverage per stop, provider freshness, alert impact, alternative plan | adapter tests + route/weather integration tests | P1 |
| E — Conversation & UI contract | follow-up continuity, context retention, Vietnamese output, hiding internal diagnostics | conversation and journey UI contract tests | P1/P2 |

## Severity and triage

- **P0:** wrong destination/entity, wrong or unverified image displayed, unsupported high-impact fact, data loss, security/privacy exposure. Block release.
- **P1:** itinerary day/stop omitted, weather/route mismatch, broken Plan B, lost conversation context. Block pilot for affected flow.
- **P2:** non-blocking presentation, wording, or performance issue. Track after P0/P1.

Every defect record must include: symptom, minimal reproduction, first failing boundary, root cause, affected flows/dependencies, code commit, regression test, CI run, and residual risk.

## Test layers

1. **Fast checks:** compile + focused unit/contract tests for each changed boundary.
2. **Integration:** affected end-to-end flow (e.g. alias → canonical place → province → itinerary → weather/route → rendered answer).
3. **Full regression:** existing autonomous-learning, conversation, media, readiness, and route suites.
4. **Field validation:** real guide itineraries and live provider observations, separately recorded. Mocked/deterministic CI cannot pass this gate.

## Current checkpoint

- Branch: `qa/image-truth-fallback-loop`
- PR: [#22](https://github.com/thanhhaitk01/hdvia/pull/22)
- Image Truth runtime gate commits: `c599fc62d36f49a2562d850150f7609e0baa6446` and `3c329b97689f6e36c46fb6376110a1f728540070`.
- Answer-time research image gate commits: `f6027180e467aaaa4fb0d5d93b921c7bf7f235af` and `e180292a25e7642376d8763514d37d3e6d5318ae`.
- Latest recorded documentation checkpoint: `522c3b641b00b76f9327d6918403019327573ae0`.
- Latest verified CI run: [#47302642964](https://github.com/thanhhaitk01/hdvia/actions/runs/47302642964) — **4/4 jobs passed** for the prior Image Truth revision (self-QA contract, compile/smoke, evidence/routes regression, core regression).
- New hardening commits: `00ae64c6d4782796fa28395639f65bcfebf6f44a` rejects malformed visual-evidence payloads safely; `7e7a545677fd96d7bf81d1b8113e6efbb37743a8` adds regression cases for malformed evidence, missing license, medium confidence, HTTP image URL, and vision-provider failure.
- New CI run: [#47304453735](https://github.com/thanhhaitk01/hdvia/actions/runs/47304453735) — **pending** at checkpoint update; do not treat these newest changes as verified until it completes.
- CI proves the automated QA suite passed for the tested QA revision. It does not prove that every live image is accurate, that live provider results are fresh, or that field/pilot gates have passed.
- QA media warehouse currently contains no approved records (`records: []`); fail-closed behavior is expected until qualifying media is acquired and verified.
- Production branch, Production data, secrets, and deployment were not changed.

## Release gates

| Gate | Required proof | Status |
|---|---|---|
| System stability | compile, focused checks, full regression, no unresolved P0 | NOT PASSED |
| Intelligence/evidence | source-backed claims, freshness, confidence and abstention tests | NOT PASSED |
| Real routes | real itinerary/provider observations; not only fixtures | NOT PASSED |
| Pilot users | documented feedback from invited guides and issue closure | NOT PASSED |
| Monitoring | actionable errors, freshness and failure visibility | NOT PASSED |
| Recovery | tested rollback/restore and incident procedure | NOT PASSED |

Update the checkpoint only from a fresh GitHub run or test artifact. A green CI run alone does not pass field, pilot, monitoring, or recovery gates.


## Image Truth runtime gate — 2026-12-04

- Root cause confirmed: ingestion already rejects non-reusable licenses and non-HTTPS image/source URLs, but the runtime representative-media read gate did not independently enforce those same conditions. A legacy or manually inserted record could therefore reach the runtime gate if it carried pixel-verification metadata.
- QA fix: `app.py` now requires an HTTPS image URL, HTTPS source URL, and `license_reuse_allowed()` in addition to the existing pixel-evidence requirements.
- Regression coverage: `tests/test_image_truth_runtime_gate.py` covers an approved CC BY 4.0 record and rejects CC BY-NC 4.0, HTTP image URLs, and HTTP source URLs.
- Commits: `c599fc62d36f49a2562d850150f7609e0baa6446` (runtime gate); `3c329b97689f6e36c46fb6376110a1f728540070` (tests).
- Status: implementation committed to QA branch; CI for this change must complete before treating the fix as verified. Production data and deployment were not changed.


## Answer-time research image gate — 2026-12-04

- Root cause confirmed: the curated-media display path now enforces HTTPS provenance and reusable licenses, but the separate Deep World Research path accepted `verify_known_image().ok` alone. That could allow a pixel-matched live discovery with a non-commercial/unknown license or missing/insecure source URL to enter the answer card.
- QA fix: introduced `_live_research_image_is_publishable()` and applied it to answer-time discoveries. It requires HTTPS image and source URLs, an explicitly reusable license, HIGH candidate confidence, successful `PIXEL_VERIFIED` output, score >=85, MATCH, observed subjects, and no contradictions.
- Regression coverage: `tests/test_image_truth_live_research.py` tests the positive case and rejects non-commercial licensing, insecure source URLs, source-only verification, and visual contradictions.
- Commits: `f6027180e467aaaa4fb0d5d93b921c7bf7f235af` (live research gate); `e180292a25e7642376d8763514d37d3e6d5318ae` (regression tests).
- Status: committed to QA only; CI verification pending. Production remains unchanged.


## Next verification focus — live image acquisition and publication path

- Trace the complete answer-time path: user query → entity resolution → image candidate discovery → candidate scoring → pixel verification → reuse-rights check → answer-card rendering.
- Verify that no SOURCE_VERIFIED or metadata-only candidate can be rendered as a representative image when live pixel verification is unavailable.
- Verify failure/timeout behavior: image withheld, answer text remains usable, and user-facing output does not expose internal diagnostics.
- Keep provider/network tests clearly separated from deterministic unit tests; do not treat CI fixtures as live visual validation.
- Do not seed the media warehouse with guessed images or modify Production assets.
