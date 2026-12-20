# HDVIA Authentication & Account Persistence

## Production requirement

Vercel Production requires `HDVIA_RUNTIME_DATABASE_URL` for the limited PostgreSQL login
`hdvia_runtime`. Preview uses `HDVIA_PREVIEW_DATABASE_URL` for a distinct endpoint.
The owner applies the B2 migration before the application checks readiness.
Vercel returns an unavailable response for account requests when durable storage is unconfigured.
[HDVIA B2 storage runbook](docs/HDVIA_1_0_B2_NEON_VERCEL.md)

## Account lifecycle

- Local email/password registration is supported.
- Google/Facebook/Zalo OAuth remains supported when provider credentials are configured.
- Users are stored in the durable database and remain available until they delete their account or an administrator deletes it.
- Self-deletion and normal administrator deletion create an `account_tombstones` history record, preserve the original identity/profile/social linkage snapshot, and release the email/phone for later registration.
- A permanent ban sets `permanent_ban=1`; the stored email/phone/social identity is then blocked from future registration.
- Deleted live user rows are retained with status `DELETED` and an anonymized login identity so historical ownership/audit references remain intact.

## Verification endpoint

`GET /api/v1/auth/persistence` returns whether the deployment has durable account storage enabled.
