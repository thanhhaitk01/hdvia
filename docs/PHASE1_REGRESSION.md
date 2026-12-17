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
