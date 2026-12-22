# Shared weather pilot
Default per-worker weather cache is 15 minutes (maximum); scheduled tracked points refresh
when due at 30 minutes, after local midnight, or if no stored forecast exists.
Forecast requests explicitly use `Asia/Ho_Chi_Minh` dates, Celsius, km/h and mm.
The per-worker cache includes precise coordinates and the Vietnam local date.
An invalid grid, unit, or date response cannot become a cache hit. A validated partial
response leaves missing values null. A read that crosses local midnight returns no old horizon.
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

Production forecast access is **HOLD** until the operator records the authorized
endpoint and service terms for this deployment. Open-Meteo's hosted free API is
limited to noncommercial use. Its CC BY 4.0 data licence and the existing
`HDVIA_LIVE_WEATHER` setting do not grant commercial hosted API access. The
existing provider, refresh, and stop settings are unchanged. An authorization
review must also confirm the permitted traffic and attribution before an online
acceptance test. See the [Open-Meteo service terms](https://open-meteo.com/en/terms)
and [pricing](https://open-meteo.com/en/pricing).

When forecasts are absent, date-mismatched or incomplete, trip planning marks
the affected dates and retains a confirmation step in Plan B and the guide
briefing. Reviewed official alerts take priority. The independent official feed
access review remains documented in the [official weather handoff](official_weather_reference_handoff_2026_12_15.md).
