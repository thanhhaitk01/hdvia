# HDVIA Authentication & Account Persistence

## Production requirement

On Vercel, account data must use a durable PostgreSQL database. Configure one of:

- `DATABASE_URL` (preferred)
- `POSTGRES_URL`
- `POSTGRES_PRISMA_URL`
- `NEON_DATABASE_URL`
- `SUPABASE_DB_URL`

The application refuses public account registration/login on Vercel when no durable database URL is configured. This prevents silently storing user accounts in ephemeral `/tmp` storage.

## Account lifecycle

- Local email/password registration is supported.
- Google/Facebook/Zalo OAuth remains supported when provider credentials are configured.
- Users are stored in the durable database and remain available until they delete their account or an administrator deletes it.
- Self-deletion and normal administrator deletion create an `account_tombstones` history record, preserve the original identity/profile/social linkage snapshot, and release the email/phone for later registration.
- A permanent ban sets `permanent_ban=1`; the stored email/phone/social identity is then blocked from future registration.
- Deleted live user rows are retained with status `DELETED` and an anonymized login identity so historical ownership/audit references remain intact.

## Verification endpoint

`GET /api/v1/auth/persistence` returns whether the deployment has durable account storage enabled.
