# HDVIA unified Preview — pre-build gate (PR 62)
The production deployment and main must not change. Automatic Git deployments stay disabled.
Use the existing QA project, separate from production. Do not use the revoked qa:neon:issue59 fixture as the reviewed baseline.
- Application: isolated HDVIA_PREVIEW_DATABASE_URL; ledger: isolated HDVIA_QA_KNOWLEDGE_DATABASE_URL; configure via secret stores, not source or logs.
- HDVIA_KNOWLEDGE_LEDGER_BACKEND=postgres and HDVIA_TASK_CHECKPOINT_BACKEND=postgres on the dedicated Preview branch and approved QA worker only.
- Apply reviewed migrations 001–003 where missing, with migration-owner credentials confined to isolated QA. Retain all current and revoked revisions. Import the reviewed baseline using explicit review and revision validation; do not delete or reset existing records.
- Run python -m qa.preview_unified_preflight with the scoped QA credentials. A pass checks ledger schema, checkpoint read and exact reviewed inventory; it does not certify worker or HTTP.
- Confirm read-only application login storage and independent worker permissions; same ledger endpoint/database on both runtimes; no production credentials; no file fallback; no publication authorization from QA.
- Existing CI uses disposable PostgreSQL, not the durable QA database. Explicitly provision an approved persistent worker before dispatching tasks; preserve bounded provider budgets and stop control.
- Pin exact reviewed SHA, require all CI checks, verify no existing deployment for that SHA, then trigger one manual Preview build (not production). Check /health, /__version, authenticated user/admin paths, checkpoint resume and live source-to-answer receipts. No promotion or domain assignment without separate acceptance.

## Initial durable worker
The existing Continuous Self-QA workflow now has an opt-in `unified_preview` manual mode.
Configure the protected GitHub environment `hdvia-preview-qa` with exact branch restriction and independent reviewer, set HDVIA_UNIFIED_PREVIEW_SHA to the reviewed SHA and place a dedicated restricted QA worker DSN in its secret HDVIA_QA_KNOWLEDGE_DATABASE_URL. No production DSN and no secrets in chat or repository.
Run the mode on the existing PR62 branch with target_sha equal to the approved full SHA. It performs read-only ledger alignment, acquires one durable lock and processes at most two public catalog gaps with approved reference-only Wikipedia access. Its completion checkpoint is durable; it does not grant publication authority, count a quality gap as closed, schedule itself, or certify all 28 processes.

## Issue 64 checkpoint transition

Use the [Phase 1 operations acceptance packet](PHASE1_OPERATIONS_ACCEPTANCE.md)
to record the independent decision, exact SHA and fingerprint, source
permission, and evidence for each stage.

Keep the worker stopped during the transition. The maintenance command uses
the existing isolated QA migration-owner connection and requires
`HDVIA_AUTOMATION_STOP=1`, `VERCEL_ENV=qa`, and both existing PostgreSQL
backend selectors. Check out the exact candidate SHA and run
`python -m qa.checkpoint_transition CANDIDATE_SHA` to produce the locked
inventory fingerprint. An independent maintainer must verify the target SHA,
the two pinned legacy payloads and the retained inventory in PR #62 before
approving that fingerprint. The authorized operator then runs the same command
with `--approved-inventory APPROVED_FINGERPRINT`. A mismatch or lock conflict
aborts the transaction. If commit acknowledgement is lost, inspect the
transition marker and catalog together before retrying. No reset or deletion
is needed. The historical review remains in its original revision.

Before dispatch, independently verify the candidate CI and the protected
environment's reviewer, exact worker SHA and monitor trust configuration.
The existing protected job consumes `HDVIA_QA_MONITOR_PUBLIC_KEY` (PEM),
`HDVIA_QA_MONITOR_RECEIPT` (UTF-8 JSON) and `HDVIA_QA_MONITOR_SIGNATURE`
(base64 Ed25519 over the exact receipt bytes). The independent monitor keeps
the signing key and latch state outside the worker. It supplies `target_sha`,
`run_id`, `run_attempt`, `issued_at` (Unix seconds), `stopped`, `signals` and
`security_state` using the existing incident contract. The receipt expires
after five minutes. An absent receipt, an active incident or a retained latch
blocks the collector. Incident delivery and remediation remain the monitor's
responsibility.

The first approved dispatch after transition rechecks the carried review
window before any new collection. A later bounded dispatch can collect only
after that fresh review commits. A restart after the catalog commit resumes
review before additional collection. Held children retain their source and
execution restrictions. Compare actual answer retests, durable attempt and
completion records, and monitor alerts with the accepted baseline before
making any runtime acceptance decision in Issue #59.


## Assessment transition
The primary intelligence diagnostic is the rotating national capability
profile, not the fixed 300-question score. Existing regression checks and the
formal release gate remain in force until independently reviewed replacement
criteria are approved. Rotating samples cover 34 provincial identities per
cycle from the existing national taxonomy; sampling is not proof of coverage.
The national handoff prioritizes exact stable gaps from the rotating profile,
deduplicates fixed diagnostic leads by national scope, and holds identity,
live and media cases separately. It grants no execution or publication.
No independent factual, operational or local-level acceptance is implied.


## Retired national review snapshot
The historical `data/staging/national-review/learning-input.json` (198 plans)
is retained for audit only. Scheduled national review never parses or falls back
to this snapshot. The active path is `data/staging/national-review/learning-input-v2.json`.
The existing CI produces a bounded v2 artifact with exact target SHA, diagnostic
and handoff; independently review the artifact before staging it on isolated QA.
No automatic copy to runtime, source-read grant, execution grant or publication
grant is implied. Missing current input reports a hold, not a successful learning
cycle. Existing user tasks, claim revisions, reference inventories and checkpoints
are not deleted or migrated by this change.
