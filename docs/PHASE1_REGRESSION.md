# Phase 1 offline regression

Use a clean, full Git checkout with Python 3.12 and the pinned CI dependencies.
The runner exports the **index**. Stage intended changes and review the diff first.
Use a disposable PostgreSQL 16 cluster on loopback with the hdvia_test role
and database creation rights. Never supply production credentials.
Set HDVIA_QA_POSTGRES_PORT and HDVIA_QA_POSTGRES_PASSWORD in the shell.
Point HDVIA_REVIEW_FIXTURES at the approved external directory containing
hdvia-selfqa-83-consolidated-review.json and hdvia-selfqa-83-staged-review.zip.

    python -m qa.phase1_regression ../phase1-results --workers 6
    node --test tests/*.cjs
    node --test qa/*.test.cjs

Use a new output directory. Inspect summary.json, components.json and per-lane
JUnit files. A zero exit requires exact pytest identities and no failures,
errors or skips. Compare groups.json with the previous inventory when reviewing
changes. Keep logs outside the repository.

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
