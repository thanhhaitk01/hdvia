# Cross-version carryover rehearsal — 2026-12-16

Adds a read-only function using the existing child reconciliation and exact
independent review contracts. The packet binds both checkpoint revisions,
cursor, current parent receipts, held child scope digests, and existing
STARTED_NOT_COMPLETED attempt markers; no old review is converted into
new-version evidence. No execution, import, migration or release authority.
It rejects archived holds (not present in the currently observed checkpoint),
incomplete review windows, scope changes, increased permissions and
unconfirmed attempt history. A separate protected transition must still
re-read the data under a trusted lock, preserve the original history and
perform fresh independent review. This patch is covered by secret-free CI
synthetic tests; the live read-only SQL comparison was recorded in PR #62
comment 7754675219, not a run of this Python function against Neon.
