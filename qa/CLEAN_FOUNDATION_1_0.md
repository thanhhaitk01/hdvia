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
