# HDVIA isolated infrastructure rehearsal

**Never merge this workflow-only branch into application branches.** It intentionally contains only the temporary runner and checks out the already-reviewed application SHA 5411ca69c1fbeb0e042721a084b53f8f465345bf separately. No legacy workflows present. No production data, credentials or releases. The environment must be restricted to this branch; use only the dedicated temporary Neon rehearsal login. No admin bootstrap, runtime cutover, deployment, domain or automation activation. Completion of this job is not the B2 release gate.
