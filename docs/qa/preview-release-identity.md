# Protected Preview release identity

The direct-file deployment controller previously sent Git metadata to Vercel,
but the running application did not receive VERCEL_GIT_COMMIT_SHA.
The version endpoint now accepts an independent, deployment-local identity
module as a fallback and rejects inconsistent or invalid values.

## Controller handoff (requires separately reviewed next candidate)

1. Pin and verify the full candidate commit and tree. Confirm a clean tracked
   checkout, protection, Preview target, STOP=1 and existing cost controls.
2. After the tracked-file admission, reject any tracked or selected path named
   _hdvia_build_identity.py. Append exactly one generated file to the upload
   manifest (do not modify the checkout or use a project-wide environment value).
3. Derive the exact bytes from the verified full lowercase 40-hex SHA:
   `raw = ("COMMIT_SHA = " + repr(verified_sha) + "\\n").encode("ascii")`.
   Validate the SHA against the pinned commit instead of accepting unreviewed
   user input. Compute the normal Vercel SHA-1 upload digest and size; include
   the file in the receipt alongside the immutable tracked-tree identity.
4. Preserve existing Git metadata and project/environment protections. Do not
   auto-deploy or change Production. The existing reviewer gate remains required.
5. After protected Preview deployment, require HTTP 200 from /__version, the
   exact reviewed lowercase SHA, no-store, and only the public fields. If absent
   or discrepant, HOLD. Repeat health, anonymous protection, and database
   verification; no release is authorized by this endpoint alone.

The generated file is not part of the tracked source tree, contains only the
public commit SHA, and must never contain environment values or tokens.
