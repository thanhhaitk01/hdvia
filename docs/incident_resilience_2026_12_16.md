# Process 28 — incident resilience and independent alerting

New candidate module: qa/incident_recovery_policy.py. This is a secret-free
classification and proposed-response contract, not an active monitor.
CI tests must verify its boundary. No production changes are authorized.

Target architecture:
- Independently hosted uptime/heartbeat monitor, plus trusted provider
  security and integrity signals. Missing telemetry is not proof of compromise.
- Durable incident ledger and deduplicated notification outbox independent of
  the application. Admin gets a minimal alert, with a separately configured
  supervisor channel. Never send credentials or personal data in alerts.
- For ordinary availability faults, pre-approved limited worker restart or
  resume from the last committed checkpoint, with cooldown, retry cap,
  independent health verification and escalation if recovery fails.
  For serverless web runtime use the provider-supported recovery mechanism;
  do not assume a long-running process can be restarted.
- For suspected compromise: stop affected automation and isolate affected
  access via separately approved controls, preserve evidence, alert immediately.
  No blind rollback, deletion, credential exposure, or automatic restoration
  of possibly compromised data. Confirm integrity and obtain independent
  approval before restoring a known-good release; rotate affected credentials
  through the administrator-controlled procedure.
- Independent monitor, response permissions, alert delivery, restore rehearsal,
  RPO/RTO and audit must be verified before claiming an operational capability.

The classifier does not authenticate signal sources, send alerts or execute
recovery. External ChatGPT hourly monitoring is supplementary, not real-time
incident response and cannot be relied upon for compromise detection.
