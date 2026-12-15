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
