# HDVIA Digital Immune System — candidate security boundary

Extends existing incident and evolution policies, not a replacement firewall.
The security latch carries suspected compromise across expired signals and
healthy observations; deterministic alert requests contain no logs or secrets.
No unlock path is provided to AI. External trusted state, atomic persistence,
alert delivery and independently authorized containment are still required.

External-content review envelopes bind approved source IDs and content hashes
to review-only actions, reject unknown grants, and exclude raw content from
review logs. This is a contract for a trusted caller, not a runtime prompt
injection detector, authenticated identity, DLP service or verified evidence.
It does not yet intercept all input, provider, tool or publication paths.

Existing GitHub/Vercel/Neon controls must remain independent. Verify WAF,
RBAC, credentials, provider telemetry, durable rate limits, data protection,
backup restore, incident outbox and protected worker deployment separately.
No changes to production, secrets, privileges, worker approval or release.
CI is secret-free and uses synthetic tests; no external probing.
