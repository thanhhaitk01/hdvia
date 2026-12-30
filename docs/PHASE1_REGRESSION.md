# Phase 1 offline regression

Use a clean, committed Git checkout with Python 3.12, Node.js, and the pinned CI
dependencies. Install `requirements.txt` plus `pytest==9.0.2`,
`shapely==2.1.2`, `pytest-timeout==2.4.0`, and `pytest-socket==0.7.0`.
The runner exports the **index** and requires it to match the candidate commit.
Use a disposable PostgreSQL 16 cluster on loopback with the hdvia_test role
and database creation rights. Put `pg_dump` and `pg_restore` from the same
PostgreSQL major version on `PATH`. Never supply production credentials.
Set HDVIA_QA_POSTGRES_PORT and HDVIA_QA_POSTGRES_PASSWORD in the shell.
Keep outbound networking blocked and set `HDVIA_AUTOMATION_STOP=1`.
Point HDVIA_REVIEW_FIXTURES at the approved external directory containing
hdvia-selfqa-83-consolidated-review.json and hdvia-selfqa-83-staged-review.zip.

Keep the authoritative copies in the project manager's access-controlled QA
storage and retain the original attachment names. On each executor, copy the
pair to a private directory outside the checkout (directory mode 0700, files
read-only for the test account). The test runner checks both sizes and digests
before launching pytest. It snapshots the verified bytes and exposes them
only to the clean lane running the sealed-import tests. The manifest in
`summary.json` records the input fingerprints. CI can use the same external
directory when an authorized runner has access to the sealed files.

| Fixture | Bytes | SHA-256 |
|---|---:|---|
| `hdvia-selfqa-83-consolidated-review.json` | 390733 | `615132b3295c94d6636d4ed8be68df7a6500fbba8154639b31b07e047dfa7138` |
| `hdvia-selfqa-83-staged-review.zip` | 27379 | `54a0d75ccd96230e3935d34aae6b6f1412713d3810c4a678f46431e3292fedd8` |

Confirm the external path and run the sealed-input module first.

    python -m pytest -q --disable-socket tests/test_selfqa_review_batch_import.py

    python -m qa.phase1_regression ../phase1-results --workers 4
    node --test tests/*.cjs
    node --test qa/*.test.cjs

The public performance workflow runs the public Python inventory and reports
the sealed module separately as HOLD. On an authorized offline runner, use
`python -m qa.dispatched_regression --sealed --junit /private/output/sealed.xml`
with the same pinned dependencies, a clean exact-SHA checkout and the approved
external directory in `HDVIA_REVIEW_FIXTURES`. The sealed run needs no database.
A successful public run is evidence for its own scope. The full Phase 1 gate
still requires the complete inventory and sealed and PostgreSQL evidence.

The live coastal reader requires a separately authorized run with external
STOP=0. Stopped CI records this one exact ID as CI_LIVE_READER_HOLD before
execution. A missing or duplicate ID fails collection. Every other selected
case must run, and any unexpected skip still fails. The Phase 1 report
separates the collected inventory, selected cases and held ID. Even with
all stopped checks passing it returns HOLD and a nonzero exit until the
remaining requirement is resolved separately. A public CI pass covers its
selected scope only.

Use a new output directory. Inspect `summary.json`, `components.json`,
`execution-observations.json`, `environment.json`, and per-lane JUnit files.
The offline stress cases and both PostgreSQL lanes run after the parallel
clean and historical lanes. This keeps the stress checks and database
transactions free of concurrent regression load and prevents shared-role
provisioning races. B2 uses STOP=1, matching backup clients and the eight-minute
B2 CI budget. All other cases retain the 45-second per-test timeout.
The summary records regression and B2 counts separately, as well as
their total. A zero exit requires exact identities and no failures, errors or
skips in any lane. Compare `groups.json` with the inventory before publishing
evidence. Keep logs outside the repository.

The clean foundation deliberately has no historical knowledge. Plain pytest
therefore cannot exercise the seeded contracts successfully on its own.
Only the listed historical cases receive selected Git blobs from the pinned
pre-cleanup revision in a temporary copy. The old media dictionary is parsed
as literals and supplied as input to the current resolver. No retired code
is executed. Sockets are disabled for that lane. Clean lanes and the separate
PostgreSQL lane never receive these historical files. Review any change to
either manifest against the actual contract of each affected test.

Representative offline checks do not attest production readiness, live data
quality, or release authorization. Keep the existing clean CI gate separate.

## Isolated batch interruption and evolution handoff

The clean candidate worker writes an immutable proposed batch close after
durable task outcomes and before closing its batch receipt. If that closing
write fails, `recovery_review` can identify a reconcilable proposal.
`recover_prepared_batch` requires the explicit stop, exact start revision,
same disposable database and per-task guards. The monitor reuses the normal
receipt checks before recovery. Partial and stopped receipts keep their
original hold. Interruptions before a proposal exists or changed underlying
checkpoints remain held. Recovery never repeats a provider call.

The unpublished-candidate negative control retains a content-addressed
diagnostic with the exact batch and review identities. The restarted QA
worker's `review_retained_retest` validates current inputs, routes the
diagnostic to process 27 or 28 and preserves independent editorial review.
No source approval, claim publication, production execution, or code
integration is conferred by either operation.

The PostgreSQL lane includes failure injection after the prepared write,
partial recovery, concurrent guard, tampered proposal, changed completion,
and a real bounded weather-watch refresh with synthetic provider output.
The native weather test verifies stored forecasts, stop, slot deduplication,
and read-only observation using the actual application refresh function.

## Archived candidate review and combined lane rehearsal

Before advancing a reconciled batch with completed candidates, retain a
content-bound queue pointer to its immutable close. The read-only observer
can page archived revisions and verify the exact completed task, attempt,
completion, learning and evidence revisions after newer work starts. A
recovered partial batch's never-executed tasks may legitimately run later;
they are not themselves queued for old editorial review. The pointer never
certifies the evidence or authorizes publication. A bounded archive review
pass uses the separate monitor login, actual offline answer negative control
and existing process 27/28 diagnostic consumer. All unresolved editorial
items remain review required; a scan cursor is not clearance. A fully
completed STOPPED batch can be reconciled while explicitly stopped, with no
provider replay, and the exact original disposition remains in history.

The combined PostgreSQL rehearsal exercises the actual native weather tick
and candidate research executor concurrently against the same disposable DB,
with synthetic provider output. Independent guards exclude duplicate work,
stop fences weather writes, research completion remains recoverable, and
only a new weather slot resumes. This demonstrates two actual isolated
execution lanes, not permission to enable any Production route.
