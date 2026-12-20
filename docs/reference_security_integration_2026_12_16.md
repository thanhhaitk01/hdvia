# Reference acquisition security connection — 2026-12-16

Connects the existing data-only Security Shield to the existing scoped
alternate-reference search and exact-reference review paths. Provider
payloads are size-bounded and fingerprinted before extraction; invalid
payloads remain held and produce no observation. Review receipts contain
only metadata, not raw content, and grant no authority. No additional
provider requests, sources, credentials or publication permission.

Synthetic tests invoke the actual collector method with a mocked provider.
This is a narrow candidate QA integration, not comprehensive protection
against prompt injection, verified source authenticity, or a live deployment.
The old approved worker and existing Neon checkpoint are untouched.
