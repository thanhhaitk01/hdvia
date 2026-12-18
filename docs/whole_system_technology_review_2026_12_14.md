# HDVIA 1.0 — whole-system technology fit review

Decision date: 2026-12-14. Candidate baseline: 522be7a. This document is a bounded engineering roadmap, not a claim of implementation or release approval.

## Measured baseline

- 13/13 CI workflows successful. Self-QA 223/300; 52 live-provider, 17 image-identity, 8 stable-knowledge holds. CI success is not release acceptance.
- 28 capability files present; capability acceptance not verified.
- Actual answer diagnostics: 33 cross-focus collision groups, 75 review tasks (40 topical/editorial, 32 live/scope, 3 media). These may overlap the 77 formal failures.
- Extended pool: 399/1200 live evaluated; 10 contract passes. One Hội An weather timeout in the latest integrated journey trial.
- Source registry: 49 registered, 15 connected; no new verified/published claims in cross-engine review. References do not constitute verified facts.

## Technology choices by layer

| Layer | Existing anchor | Next technology / pattern | Acceptance before adoption |
|---|---|---|---|
| Vietnamese recognition and language | knowledge_recognition, language_core, guide_structure | Evaluate VnCoreNLP segmentation/POS/dependency parsing in offline QA; preserve name and diacritic handling | Actual Vietnamese holdout set, no new identity collisions, memory/startup budget |
| Knowledge retrieval | knowledge_layer, knowledge_graph_engine, knowledge_cognition | Benchmark PostgreSQL full-text search with GIN and exact entity/facet filters; evaluate hybrid ranking only after baseline | Recall and latency against same query set; no scope or provenance regressions; migration review |
| Reasoning and evidence | cognitive_evidence_bridge, knowledge_claims, knowledge_sync_engine | Claim-linked composition, explicit constraints, versioned provenance; evaluate semantic entailment in a separate held lane | Independent reviewed examples, preserve dates/units/scope, no model-only verification |
| Responses and guide scripts | response_structure, guide_narration_engine | Evaluate evidence-grounded generation and Ragas faithfulness as auxiliary QA; human review for spoken/written style | No invented facts, distinct coach/site/article outputs, realistic read-aloud duration; report actual model cost and latency |
| Self-learning and research | selfqa_research_queue, answer_depth_review, research_completion_ledger | Exact task reconciliation and revision-bound review receipts (implemented in the adjacent candidate change) | No duplicate or lost cases; no score or publication authority; confirm actual CI report |
| Travel operations | api_adapters, forecast_recovery, journey_data_fusion | Evaluate Open-Meteo multi-location request batching, scope-aware timeout/fallback; check commercial terms | Every coordinate/date maps correctly; missing data stays missing; official warnings retain priority; no unapproved calls |
| Media | image_entity_resolution, media_warehouse | Exact entity/source identifiers, perceptual-hash duplicate screening, independent visual review | Rights/attribution and identity review; hashes do not prove subject identity |
| Reliability and operations | provider_budget, workflow_resilience, task_checkpoint_store | Bounded retries, idempotent tasks, structured trace correlation; evaluate OpenTelemetry without exporting private data | Failure recovery, explicit deadlines, no new external service or production write until reviewed |
| Security and release | real_world_readiness, verification_policy_engine, db_migrations | Contract tests, least-privilege access, dependency audit, migration rollback rehearsal | Actual authenticated isolated test and acceptance evidence, no live privilege changes, no deploy until release gates |

## Constraints

Do not introduce parallel engines for existing responsibilities. No new dependency, model, API key, paid service, database migration or deployment in this change. Evaluate library licenses, commercial service terms, operational cost and privacy before activating any external capability. No automated approval of research, image identity or language fidelity. Keep public release locked.

Reference documentation (technology evaluation only):
- https://github.com/vncorenlp/VnCoreNLP
- https://www.postgresql.org/docs/current/textsearch-indexes.html
- https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/
- https://open-meteo.com/en/docs
- https://opentelemetry.io/docs/languages/python/

## Candidate integration checkpoint after 46c459a

- 13/13 workflows passed at 46c459a. Unified work queue: 77 formal cases + 75 response review tasks, 19 exact links, 133 unique review units. No authorization to execute or publish.
- Media layer: source-file alias and retained original SHA-256 duplicate review integrated in existing media warehouse and Self-QA. Approved-image selection additionally suppresses equal retained byte hashes within the same entity. dHash64 calculation and Hamming distance implemented for already normalized grayscale thumbnails, tested on synthetic input only. No real perceptual scan or decoder is connected; no new pixel identity approval.
- Other library evaluations remain proposed, not installed. No changes to production dependency list, database, provider call budget, or deployment.

## Forecast date-slot alignment candidate

After c326749: all 13 workflows passed; media scan covered 17 stored records and one duplicate source-file group. The next candidate implements exact date-slot alignment in the existing itinerary weather normalization, including Vietnam-local fallback dates and conflicting-duplicate holds. Seven tests cover gaps, actual itinerary slot selection, mocked provider output and invalid dates. No provider batching, extra calls, safety clearance or live performance improvement is claimed.

## Retrieval cache revision checkpoint

Candidate after a81e5c6: the existing knowledge ranking and exact-place index now include curated and reference file revisions in their cache keys. File loaders also use revision-bound caches. Five regression tests exercise atomic replacement, reference withdrawal, reference status, warm cache and existing cache interfaces. This does not activate PostgreSQL FTS/GIN or claim a database speedup. No migration, provider call, new dependency or publication authorization.

## Stage-level observability checkpoint

At 3742c15, the isolated performance workflow passed: three runs measured conversation p95 7.60–25.05 ms, with no network or production DB. The previous `ai` timing includes authentication and context, so it is retained for compatibility while separate fixed-name `context`, `analysis`, `reference`, and `postprocess` durations are added to existing request-local Server-Timing and QA sampling. No request content, identifiers, telemetry exporter or third-party dependency is added. New phase timing evidence is pending CI; the stages exclude some work (including reauthentication) and are not intended to sum to total app time. No live latency improvement claimed.

## Vietnamese request-format recognition checkpoint

Candidate after cd78ce2: 13/13 prior workflows passed. Response focus, response planning and guide article-format paths now share literal request-cue matching with exact accented tokens and optional plain-token matches. No change to name recognition, publication authority, or external calls. Eight regression tests pending CI. VnCoreNLP is not installed; grammar and semantic quality still require independent review.

## Causal evidence gate checkpoint

At 10ef02d all 13 workflows passed, Self-QA 223/300. The next candidate applies an explicit causal-scope gate to topical lookup and legacy fallback, including plain and mixed Vietnamese input. Existing specialist reviewed explanations remain unchanged. Four targeted tests added; CI pending. No semantic model or RAGAS installation, score change, source acquisition or publication claim.

## Draft fidelity review checkpoint

At fd2ea69 all 13 workflows passed, Self-QA 223/300. The existing optional generated-claim review boundary now reports per-claim lexical differences in numerical/date markers, units, polarity and uncertainty/legend wording. All changed text remains held for independent semantic review even when no marker differs; exact text is not certified as true. Eight tests added; CI pending. This is preparation for grounded generation, not an enabled generation provider or RAGAS implementation. No API calls, new dependencies, publication or score change.

## Narration evidence trace checkpoint

Candidate after f52d52f: retain exact claim IDs, subject/facet and normalized fact hash for emitted narration paragraphs, with separate duration-omitted observations. These are render traces, not verification or publication receipts; an omitted occurrence can also be emitted in a different facet. Article legends retain an explicit distinction from verified history. Four tests include replay of reviewed packaged data for Hoi An Ancient Town and My Son, with both coach/site and spoken/article structures. No external model, new paid provider, factual publication or literature-quality acceptance. CI pending.

## Offline grounded narration handoff checkpoint

Candidate after 10ad4a4: the existing narration engine can prepare a bounded, exact-text, entity/source/revision-bound offline packet from trusted reviewed records and recheck it against the current supplied snapshot before draft fidelity review. Eight tests use real packaged Hoi An Ancient Town claims and reject changed, withdrawn, forged or mismatched packets. This is not a production ledger snapshot fetch, live generation adapter, automated semantic verifier or publication authorization. The fixed-method advisory gateway remains unchanged and may not receive narration prompts. No new dependency or provider call. CI pending.

## Parallel integration checkpoint

At 6b0657b all 13 workflows passed; Self-QA remained 223/300 (52 live,17 media,8 stable). This batch adds a disposable PostgreSQL FTS/GIN integration pilot using reviewed packaged text, validates index and scan result parity for four lexical queries, exact entity filtering and deletion. It does not replace runtime ranking or migrate Neon. It also requires all four new stage metrics in the existing performance gate, and holds low daily itinerary risk when rain/wind metrics are incomplete while preserving known high indicators and official warning priority. Six new targeted tests plus existing fixture updates; CI pending. No external model, production writes, new dependency or deployment.

## Four scoped architecture evidence supplements

At f70855a all 13 CI workflows passed, including the disposable PostgreSQL FTS/GIN pilot and isolated performance gate. Four stable publisher-supported architectural examples added to the existing curated file and exact example receipts: Hoi An restoration, Hanoi archaeological/building layers, Da Lat railway roof form, and HCMC city hall layers. Three publisher pages read; Da Lat provincial portal supplied an indexed excerpt only and direct page extraction was unavailable. These are short original Vietnamese summaries, not copied articles, and do not establish the prevalence of misconceptions, independent multi-source review, formal acceptance or production publication. Retain PARTIAL for the original broad misconception question. Two tests pending CI. No production DB writes or deployment.

## Blockchain-derived integrity integration (no blockchain)

Use RFC 9162 section 2.1 tree shape and SHA-256 leaf/node separation for the ordered packaged knowledge history; HDVIA-specific deterministic JSON, not interoperable CT or RFC 8785. The existing file checksum remains enforced. The existing isolated performance workflow now produces a commit-scoped root and verifies sample inclusion paths. A disposable PostgreSQL test checks revocation changes the snapshot root. Plain SHA-256 content identity is available as a utility, not an IPFS service or document archive. Independent signing/retention and comparison with a prior trusted root remain pending; self-checks are not authenticity, factual truth, append-only consistency or publication proof. No new dependencies, production database migration, network, personal data ledger, blockchain or deployment. Reference: https://www.rfc-editor.org/rfc/rfc9162.html#section-2.1 . Seven tests pending CI.

## Hash-linked event journal and retained Merkle baseline

At 908f7f5 all 13 workflows passed. Isolated CI job 151341194399 observed 10 packaged history rows, 3 sample inclusion checks and root d586aa7abcb37b18e02931f868f701aff4f8cc065694d2eaa2567ef39432d172 at actual checkout e66b97c2900f6f6f014b9f12442072095006ae90 (PR merge checkout). The next candidate compares the packaged prefix with that repository-pinned baseline; this is not an independent signature or cryptographic consistency proof. Local knowledge events now link each new record to the exact preceding record digest; publisher and consumer validate links under existing locks, retaining legacy prefixes. Shared PostgreSQL retains revision CAS unchanged. Six new tests; no network, migration, new dependency, blockchain, token or deployment. A fully rewritten journal or truncated suffix still needs independently retained checkpoints; no automatic repair or authenticity claim. CI pending.

## Completion journal revision boundary

At 1f91444 all 13 workflows passed. Read-only inspection found 571 retained completion rows and four repeated historical record IDs, version 2.4.2. Preserve old order and do not claim historical identity reconciliation. Replace size-only invalidation with device/inode/size/mtime/ctime revision checks, reject incomplete or invalid local records rather than silently skipping, and refuse append on detected replacement before write. Existing shared PostgreSQL CAS is unchanged; external unsynchronized writers and truncation still require independent integrity checkpoints. Five tests plus existing concurrent replay suite explicitly added to CI. No document bytes acquired, no content-addressed archive installed, no production write, no new service, blockchain or token. CI pending.

## Content identity and disposable deduplication pilot

At a96186a all 13 workflows passed. Read-only inspection found 689 retained compact candidate rows. The next candidate adds a full SHA-256 content binding to new compact evidence rows while preserving existing source/entity/task/revision-based evidence IDs; shared reads reject modified bindings. Legacy rows remain unchanged. Existing isolated CI replays the actual packaged candidate file into temporary content-addressed files and reports unique payload bytes and duplicate occurrences, with no source rows collapsed. Four targeted tests plus existing scope suite. Not production blob storage, full-document preservation, rights clearance, source independence or factual verification; no acquisition or external calls. CI pending. No blockchain, currency, production writes or deployment.

## Task admission and same-host exclusion

At ec5ab55 all 13 workflows passed. CI job 151344910366 at PR merge checkout 534dfc72de88a3ad57eaeb0fcb1d25498f1d86b6 replayed 952 compact candidates: 656 unique objects, 296 repeat payloads, 92,043/307,225 canonical payload bytes potentially saved (~30%). These counts reflect that checkout, not the previous 689-row direct branch inspection or total storage savings. This candidate preflights the existing bounded task scan, drops exact duplicate input IDs and holds conflicting variants rather than choosing permissions; local file-mode execution now takes a nonblocking same-host per-ID lock while shared mode keeps PostgreSQL guard. Five targeted tests; existing research integration suite included. No parallel execution of different tasks enabled, no distributed lock guarantee or exactly-once external calls, no archive or production deployment. CI pending.

## Consolidated technology intake boundary before whole-system QA

At 1e15a41 all 13 workflows passed; Self-QA 223/300, 77 held, release locked. This batch adds opt-in 1–4 worker execution of existing **pure, isolated candidate-planning** stages, with coordinator-only checkpoint commits and unchanged dependency, lease, pause and start caps. Not parallel live acquisition, Block-STM VM, or a production scheduler. Detached Ed25519 manifest verification binds actual CI integrity/dedup artifacts to checkout and exact bytes; uses the cryptography dependency already installed through Authlib; ephemeral key is never a trusted release signer. Four new tests and existing automation control suite. No production keys, credentials, data writes, deployment, new service or token. Pending CI.

Technology decisions for 1.0: keep existing PostgreSQL CAS and policy state machine instead of blockchain smart contracts; retain Merkle and hash-linked journal + content identities. FTS/GIN and content storage remain isolated pilots. C2PA requires a maintained verifier, actual source asset and trust policy, not self-declared metadata; do not add fake verification. W3C VC requires reviewed issuer, key lifecycle, revocation, privacy and verified registry; do not issue credentials or grant roles. Independent signing requires a managed trust anchor and authorized signer, not a PR key. Do not enable live parallel acquisition before budget/provider and durable shared-storage review. VnCoreNLP, RAGAS, OpenTelemetry and multi-location weather require separate measured/terms review; no unreviewed production dependency. Freeze technology intake after this batch and run whole-system diagnostics against a single pinned candidate. No blockchain network, currency, token, NFT or cryptocurrency payments.

## Reviewed AI and blockchain technology intake (2026-12-14)

Prior candidate bb3ca0a: all 14 listed PR workflows successful, including 26-process control loop, not formal release. This batch adds actual OpenTelemetry SDK 1.46.1 in the isolated performance job only, with an in-memory exporter and three real offline ledger/retrieval spans; no production auto-instrumentation or telemetry backend. Adds pure Open-Meteo multi-location parameter and response validation using exact requested order, conservative non-overlapping grid tolerance, unit/timezone/date checks and existing unknown-day alignment. No HTTP calls, no live forecast authorization. Four targeted tests and real SDK pilot pending CI.

Remaining intake decisions and conditions:
- VnCoreNLP upstream GPLv3+ and Java/model requirements: isolated tooling and legal/distribution review, not import into application. https://github.com/vncorenlp/VnCoreNLP/blob/master/LICENSE.md
- Ragas Faithfulness requires a compatible evaluator; use existing deterministic checks, reserve Ragas for approved evaluator and reviewed public/synthetic benchmark. https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/
- OTel documentation https://opentelemetry.io/docs/languages/python/instrumentation/ ; pin verified package release https://pypi.org/project/opentelemetry-sdk/1.46.1/ in QA only.
- Open-Meteo docs https://open-meteo.com/en/docs and https://open-meteo.com/en/pricing : data attribution and hosted API commercial terms distinct. No subscription or bypass. Batch proximity gate deliberately rejects ambiguous nearby points. No automatic rollout to current single-point adapter.
- C2PA official SDK requires original media, trusted certificate policy, validated manifest and asset; do not treat a metadata flag as a signed proof. https://github.com/contentauth/c2pa-python/blob/main/docs/usage.md . Keep original-byte integrity, visual identity and rights gates separate.
- W3C VC 2.0 https://www.w3.org/TR/vc-data-model/ : issuer authority, private signing keys, expiry/revocation and registry trust required; no real credential issuance or role grants. No public personal records or blockchain.
- FTS/GIN, Merkle, event chains, content hashes, Ed25519 and parallel planning retain existing tested scope; actual production storage, runtime NLG, independent signature authority and live concurrent execution require separate acceptance. No paid service or production deployment. Do not label candidates as integrated production technologies or raise Self-QA scores on this basis.

## Final isolated SDK intake batch

At eb5ab2f all 14 PR workflows passed. Actual isolated OpenTelemetry four correlated spans, Ed25519 detached signature negative control, 952-row compact content replay and weather batch contracts passed. This batch adds a single bounded SDK job: Ragas 0.4.4 ExactMatch for real recognition of two fixed public place labels (no LLM, no faithfulness claim), c2pa-python 0.39.1 Reader negative control on locally generated unsigned PNG (not trusted signed media validation), VnCoreNLP v1.2 pinned upstream commit 62bbc58fe5d113c898eae112656be97dcf50b3a0 Java word segmentation separate from application and not redistributed. Adds internal synthetic verification receipt lifecycle test using existing Ed25519 library; not W3C VC interoperable issuance, not identity approval or role grants. SDK sources: https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/traditional/ ; https://pypi.org/project/ragas/0.4.4/ ; https://pypi.org/project/c2pa-python/0.39.1/ ; https://contentauth.github.io/c2pa-python/api/c2pa/c2pa/index.html ; https://github.com/vncorenlp/VnCoreNLP/tree/62bbc58fe5d113c898eae112656be97dcf50b3a0 . CI pending. No production dependency changes, keys, credential issuance, paid API, blockchain or deployment. GitHub runner/package downloads use resources; no claim of zero total cost. Formal release remains locked. Full regression after this batch passes, no feature expansion.

## Technology intake verified in isolated CI; one whole-system diagnostic authorized

Candidate b8f75f95e48827d4d493875dcd5a5326659c2de9: all 14 listed PR workflows passed. Performance run 49199299903, jobs 151352795868 (disposable PostgreSQL), 151352796108 (SDK pilots), 151352796114 (performance), checkout 63eb64aeb407c7e4dd93882c11af86fd61cd5d3a for PR SDK evidence. 167 targeted tests passed in the main test invocation. Ragas ExactMatch: 2/2 actual recognition IDs correct, positive/negative control passed, no LLM faithfulness. C2PA Reader: unsigned locally generated PNG correctly has no manifest; no trusted signed asset verification. VnCoreNLP 1.2 word segmentation: two fixed sentences retain Hội An and Mỹ Sơn; observed 1222.56 ms startup+segmentation, 2048 MB heap limit (not measured RAM), no NER quality assessment. Internal synthetic Ed25519 receipt: two tests passed, not interoperable VC or official identity verification. OTel four correlated in-memory spans; no telemetry backend. FTS/GIN, content deduplication, parallel planning and signatures remain scoped pilots, not production rollout. Weather multi-location contract passed fixtures; provider terms and live binding still pending.

Self-QA run 49199302879: 223/300; 52 held live provider, 17 media identity, 8 stable research; no reported technical gate failures; release locked, deployment unauthorized. Report SHA256 499782c4fab6f057e828ef5ca1ce17e4f04679dc88ef130a39654bd2726978db. No score uplift based on SDK tests. Operator request authorizes **one complete isolated regression**, not release or production changes. This document-only successor retains exactly the same application code and invokes the existing bounded push-triggered complete-regression workflow. Verify the actual run head and artifacts before asserting test results. Full 28-capability related-suite mapping is diagnostic evidence only; actual PC/Mobile, live auth/database/permissions, providers, production performance, rollback, and pilot acceptance remain required. No merge, production write, automatic deploy, new paid service, blockchain or token. Freeze technology additions; use regression findings and the 77 held questions as next work, without changing acceptance criteria.

## Repair pass following full regression d3a69df

Push run 49200164135 job 151355625482: 2508 passed, 7 failed, 44 skipped, 447 subtests passed; related-suite map 27 pass / 1 fail, not capability acceptance. Route response now explicitly distinguishes geographic distance and unknown road travel time, suppresses straight-line corridor suggestions without live route; aggregate preserves MIXED_DEGRADED instead of labeling it LIVE. Three provider tests aligned with actual empty/error semantics; valid dated seven-day fixture exercises the real default adapter and new mixed-state test retains error/unknown risk. UI label test matches approved title; DOM fixture models aria attributes, no obsolete header, busy click guard; signed context test checks retained authorized journey, refreshed explicit subject, user/session scope instead of opaque-token byte equality. No relaxation of live data, identity, authorization, or formal score. Targeted regression CI pending; do not deploy or rerun full regression until results verified. No production writes, new paid service or build.

## Focused intelligence and uncertainty batch

At 8935d8d, 14 PR workflows passed and the targeted repair step passed 33 tests. Self-QA remained 223/300; full regression not rerun. This batch preserves known weather indicators when some fields are missing, rejects invalid WMO/numeric inputs and holds low-risk judgments for incomplete forecasts. It also deepens two curated architecture answers, with Huế grounded in ICOMOS 1993 evaluation pp. 124–125 (https://whc.unesco.org/document/154016, document text and page images checked) and Hội An in UNESCO Brief synthesis and Authenticity (https://whc.unesco.org/en/list/948/). No new dynamic, prevalence, or independent multi-source assertion. Exact focus receipts retain entity/record/source binding and PARTIAL scope for specific architecture requests. Legacy claim deduplication preserves suffix qualifiers and punctuation. Fifteen new targeted cases plus existing related tests pending CI. No production write, API purchase or deployment.
