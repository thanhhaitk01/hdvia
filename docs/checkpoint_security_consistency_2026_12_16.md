# QA checkpoint security consistency — 2026-12-16

The local SQLite recovery verifier now checks the saved pause flag, security
intake fault, security latch and alert outbox as well as deterministic task
outputs. Held, incomplete or legacy-without-security-metadata snapshots
cannot be accepted as clean resumable QA checkpoints. This does not delete,
clear or alter a hold. Export and restore validation remain local QA only.

A valid historical snapshot is not current security clearance. The result
explicitly denies resume authorization and does not verify an independent
current security state. Restoring a pre-incident snapshot still requires an
independent controller with a separately protected current security ledger.
This change neither implements that controller nor migrates the Neon
checkpoint or activates a worker. Synthetic regression tests cover the
held snapshot, missing metadata, pause/fault and the historical-state limit.
