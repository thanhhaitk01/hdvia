# HDVIA 1.0 — clean foundation

Baseline: 5334754ed22a59149f48552622b2f802eb1ca827, preserved on qa/issue-59-release-gate. No production data changes.

## First isolation boundary: learning input and transient state

The following packaged runtime snapshots are intentionally absent from the 1.0 checkout. They are recoverable from the baseline commit and must not be copied into a fresh runtime. They are not verified claim revisions.

- `data/acquisition/candidates.json` — 220659 bytes, baseline blob `2f849420a5270ff75a69b6f34432b7d8c524704f`
- `data/acquisition/continuous_learning_candidates.json` — 26027 bytes, baseline blob `d78f2c56c5462024ebee70f661cb8447c9d8f09c`
- `data/acquisition/continuous_learning_state.json` — 52214 bytes, baseline blob `d61e9817a43cffc8d77463ba3eeab6e8fddd2253`
- `data/acquisition/knowledge_change_state.json` — 340928 bytes, baseline blob `c4127ad23516f796e1f64b02ba21c510fc110881`
- `data/warehouse/smart_knowledge_cache.json` — 303860 bytes, baseline blob `5bf630ea0f560457bac1be6acc0b9a991d29b279`

The continuous-learning worker uses empty defaults for missing candidate observations, candidate queue and smart profiles. The observation detector initializes an empty observation mapping when its state is absent. These files may be created by a new runtime; this is not a purge instruction for a running environment.

## Boundaries and remaining work

- Preserve the complete application, data schemas, source policies, administrative identifiers, and QA fixtures until dependencies are reviewed.
- Remaining packaged seeds, evidence, research completion records, memory, source inventory, and shared QA database are **not** certified clean or removed by this step. Inventory their consumers and separate historical fixtures from the new runtime. No old database import or reset.
- Existing exact-revision, source permission, independent review and publication restrictions remain in force.
- Baseline CI: 13/14 workflows passed; the national input producer exceeded its 2 MiB cap and the existing QUESTION_GATE did not pass. Do not represent a missing store as a passing end-to-end learning cycle.
- Verify a clean isolated runtime, actual source-to-answer receipts, independent review, and all 28 process dependencies before any merge or deployment. No additional paid infrastructure authorized.

## Second isolation boundary: prior research records

The following packaged learning stores are removed from the active 1.0 tree. Their immutable original blobs remain in the preserved baseline; no database or live journal has been truncated.

- `data/warehouse/autonomous_learning_memory.json` — 4696216 bytes, baseline blob `c4747f724924a487f7dca529a8b01fdc8a82bf7e`
- `data/warehouse/research_memory.jsonl` — 244893 bytes, baseline blob `368f4447cb22106110ebecf271d763ac493ac944`
- `data/warehouse/research_completion_ledger.jsonl` — 327057 bytes, baseline blob `7d83d67c646283759ef6c040070a8a36a2eb556e`
- `data/warehouse/research_evidence_candidates.jsonl` — 619748 bytes, baseline blob `7855c3512d20a43c7e8b90710f6ed773ecb77f19`

The existing file-backend readers handle absence as an empty store; a fresh local runtime can create its own task memory, evidence candidates and completion history. This prevents old completed tasks and cached evidence from automatically suppressing new research. The shared PostgreSQL backend is deliberately **not** reset or pointed at the old QA database for this clean foundation. Its isolation and initial inventory require separate acceptance.

Packaged verified claims, typed knowledge seeds, identity catalogues and QA fixture inputs remain pending dependency review; the old preview preflight explicitly requires the historical seed and validated ledger. Removing those files without separating the fixture and runtime contracts would break that preflight. This commit does not certify a clean knowledge store, executed collection or passing CI.

## Third isolation boundary: event propagation and learning checkpoints

Remove these historical packaged runtime snapshots together, not from any live database. In particular the event log and synchronization cursor must start at the same generation, otherwise the old cursor can skip new events or refer to a missing event.

- `data/warehouse/knowledge_events.jsonl` — 106982 bytes; baseline blob `cb103e7c7bd1edd1619962e087833d7c3990103c`
- `data/warehouse/knowledge_sync_state.json` — 70 bytes; baseline blob `42c84e67ddf9df26305992af379b10852214a526`
- `data/warehouse/downstream_propagation_receipts.jsonl` — 6956 bytes; baseline blob `ab6c7c5ec1219ece8a3d6d2d28d53966fa0e30a1`
- `data/acquisition/recognition_gap_queue.json` — 1233 bytes; baseline blob `61171f09449f6ae84182ec9b1c1a3fdc1c16b426`
- `data/acquisition/autonomous_learning_loop.json` — 20728 bytes; baseline blob `cfd06802287df9619f01cef7b22c925a4eeb3aab`
- `data/acquisition/continuous_knowledge_media_state.json` — 29463 bytes; baseline blob `88db9f80f02b7cd2e3653b03cf7032c6a4880da1`

The existing event reader accepts an absent file as no events, the sync engine initializes cursor zero, and the recognition planner starts from an empty cursor. The media worker accepts missing state; the autonomous learning report is generated by its own worker. The added test exercises the real local event producer and consumer from an empty store, including restart and idempotent replay. This is not a database reset, a source acquisition authorization, or a claim-publication grant.

### Remaining data and deployment gate

The legacy knowledge readers still consume the packaged curated reference, typed seed and checksummed claim ledger. The existing preview preflight explicitly requires historical nonempty inventory, and the regression suite includes tests expecting old seed contents. A clean authoritative database must have a separately verified initial inventory and a fresh checkpoint namespace; do not silently treat a missing or corrupt ledger as a valid empty ledger or bypass the existing independent review. Administrative identities, source policies and technical fixtures remain distinct from learned facts. No new Vercel deployment until a verified clean runtime and the end-to-end source-to-answer loop have passed.

## Fourth foundation change: explicit empty PostgreSQL genesis

The historical backfill method refuses empty records, which is correct for historical imports but prevents a clean start. The new `PostgresKnowledgeLedger.initialize_empty_foundation(expected_epoch=...)` is a separate operator-only method: QA/preview environment, independently reviewed database epoch, generation zero, not ready, no claim revisions and no task checkpoints, checked under transaction locks. It marks only the fresh ledger ready. Missing/unavailable data remains distinct from a verified empty snapshot. No automatic initialization, truncation, legacy import, claim publication or grant change is introduced. The original backfill and runtime read guards remain intact.

Two PostgreSQL integration tests cover empty genesis, first revision, restart, wrong epoch, production refusal, replay refusal and refusal to discard prior task checkpoints. They must run against disposable PostgreSQL before acceptance. This change is code only: no database was initialized. The old packaged typed/legacy knowledge files, legacy preflight and other source-dependent fixtures still require separation; this method alone does not make the application a clean deployed runtime.
