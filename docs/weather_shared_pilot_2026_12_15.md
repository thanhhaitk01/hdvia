# Shared weather pilot
Default per-worker weather cache is 15 minutes (maximum); scheduled tracked points refresh
when due at 30 minutes, after local midnight, or if no stored forecast exists.
The existing seven-day UNKNOWN contract remains. Opt-in HDVIA_SHARED_WEATHER_CACHE=1
requires the additive application migration and isolated Vercel Preview PostgreSQL.
Shared mode validates exact request date/scope, units and complete forecasts, uses
a durable global provider lease, commits before calls, respects Retry-After and
limits pilot attempts to 1000/UTC day (internal cap, not a provider entitlement).
A miss while busy/unavailable is UNKNOWN, not stale success. No inline retry,
alternate credentials or new provider enabled. MET Norway remains an offline
candidate; official warning access remains a separate authorization issue.
Before production opt-in: independent concurrent Preview exercise, permissions,
cache latency/cost review, provider terms and seven-day coverage verification.
No deployment, publication or release authorization.
