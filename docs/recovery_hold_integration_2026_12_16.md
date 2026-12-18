# Exact recovery handoff — 2026-12-16

Connects process 28's existing recovery plan with the existing editorial
hold checkpoint. When an exact independently reviewed missing-evidence
task moves out of the active catalog window, retain the deterministic
recovery request next to the immutable scope and completion receipt.
Recompute the plan from the reviewed row rather than trusting copied
authority; validate the stored identity and policy on read. Older hold
records without this optional field remain readable; there is no backfill.
Tests cover exact handoff, idempotency, changed completion, stale review
and a modified authority flag using a synthetic checkpoint store.

This does not execute a retry, change source selection, grant permissions,
migrate an older approved worker SHA or alter Neon. A fixed trusted executor
must independently re-read current completion and durable attempt receipts,
apply budgets and security checks, and acquire a lease before any new work.
