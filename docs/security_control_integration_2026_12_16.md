# 27–28 local control integration — 2026-12-16

Connects the existing independent incident classification and security latch
to the existing local SQLite candidate-planning Ledger. The latch and minimal
critical-alert outbox commit atomically. Claim and finish re-check the hold;
normal pause/resume cannot clear a security latch. Tests exercise in-flight
work, restart, stale healthy signal, parallel work, ordinary availability
fault and atomic rollback. The local database is not an independent production
security boundary: direct DB access or restoring an old file could bypass it.

This is an actual QA control-path integration, not provider telemetry, a
Production kill switch, authenticated monitor, a notification sender, or a
grant of execution permissions. Keep the existing exact-SHA Preview worker
and Neon checkpoints unchanged. Before live activation require separately
protected security state, authenticated monitor, atomic outbox delivery,
independent approval and tested cross-version migration. Do not connect
untrusted AI output directly to the signal intake.

Process 27 proposal/AST review and paired-case comparison remain review-only.
No automated source writes, deployment, external requests or credential access.
