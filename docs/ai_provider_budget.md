# External AI and the HDVIA monthly budget

HDVIA assigns $25 of its $100 monthly operating budget to AI. The allocation also includes $50 for Vercel through December 30, 2026, $15 for Neon, and $10 contingency. The AI meter covers only calls made through the approved HDVIA text gateway.

## Current routing

| Entry point | Behavior |
| --- | --- |
| Open API Copilot and Tour Agent | Local composition and allowlisted local journey summaries. |
| AI Connect Ask and Knowledge Gap | One explicitly approved Gemini or OpenAI-compatible text endpoint. Calls require `external_ai_consent: true` and a committed reservation. Only the submitted question and, for Knowledge Gap, the submitted place and domain leave HDVIA. |
| Self-Update and inline conversation enrichment | Historical queue rows and ordinary conversations stay on disclosure hold. |
| Preview cognitive review | Local symbolic review is available. Live model review is on hold. |
| Image verification | Outbound pixels stay on hold pending verified image-token bounds. Existing strict publication gates still require pixel evidence when configured. |
| External World relay, legacy direct AI adapters, and free advisory | Live requests stay on hold. Synthetic advisory tests retain their existing fixture path. |

There is one selected outbound recipient. Provider errors, missing usage, budget exhaustion, and configuration failures return a hold. There are zero automatic retries or provider fallbacks. The response exports only answer text and safe status metadata after accounting.

## Approval and PostgreSQL

The feature defaults to disabled. Use the existing production PostgreSQL database with an owner-provisioned `hdvia_ai_budget_runtime` LOGIN role with NOINHERIT, no role memberships, no object ownership, and no elevated privileges. Apply [the additive owner migration](../migrations/008_ai_spend_budget.sql) in that database. The migration grants the role access to the budget schema. Use a dedicated secret DSN in `HDVIA_AI_BUDGET_DATABASE_URL` and keep the existing website runtime role and credentials separate. All enabled production instances must point to the same budget database. An inactive installation can leave this migration unapplied.

An authorized owner must verify the provider account, exact HTTPS endpoint, model availability and returned model version, retention terms, billed unit types, request semantics, and current USD rates before adding configuration. Review account-level billing controls and confirm they cover any use outside HDVIA. Review the tokenizer bound for the fixed request shape and the provider's completion cap before allowing the gateway to send. The Gemini adapter requires support for disabled thinking. The compatible adapter requires a single nonstreaming chat completion whose output cap includes billable completion tokens. Costs beyond the approved unit rates or account identity need a new review.

`HDVIA_AI_APPROVAL` is one JSON object with these exact fields.

| Field | Required value |
| --- | --- |
| `provider` | `gemini` or `openai_compat`. |
| `base_url` | Approved HTTPS API base. Gemini uses `https://generativelanguage.googleapis.com/v1beta`. The compatible base must match `HDVIA_OPENAI_COMPAT_BASE`. |
| `model` | Exact approved model from `HDVIA_GEMINI_MODEL` or `HDVIA_OPENAI_COMPAT_MODEL`. |
| `response_model` | Expected immutable response model identifier. |
| `review_until` | Offset-aware expiry within 31 days. |
| `purposes` | One or both approved purposes from `interactive` and `knowledge_gap`. |
| `max_input_tokens` | Reviewed upper bound from 512 through 8192. The app reserves the entire input allowance. |
| `input_micros_per_million`, `output_micros_per_million` | Verified integer USD micros per million tokens. |
| `per_request_micros` | Verified integer USD micros for fixed request charges. Use zero only after confirming no fixed charge. |

Store the endpoint credential in its provider-specific secret. Activation requires `HDVIA_AI_OUTBOUND_ENABLED=1` in production and an approved profile. `HDVIA_AUTOMATION_STOP` holds requests immediately when set to a value other than `0`. Leave outbound off when model access, account terms, prices, or provider-side spend limits remain unverified.

## Meter and alerts

PostgreSQL serializes reservations against one UTC-month balance before a network request. It caps production admissions at $25 of reserved and charged usage and 10,000 attempts per month, with one response and an output cap of 384 tokens for interactive and discovery requests. App-recorded amounts use provider-reported token counts and the reviewed rates. A valid response settles its reservation exactly once. An ambiguous timeout, missing usage, or abandoned call keeps the reservation charged. Unexpected usage opens a shared circuit across provider and month changes, pending owner review. The ledger stores model, token and rate metadata with random request identifiers and no prompt, user identifiers or provider payloads.

Run `python -m ai_spend` from the production operator environment for the month, reserved and charged balance, confirmed usage estimate, attempt count, and alert level. Structured `hdvia_ai_budget_threshold` warnings are emitted on the first crossing of 50%, 75%, and 90% and the highest crossing is retained in the monthly row. Connect this event to the deployment's approved alerting sink before relying on out-of-band delivery. Compare the ledger against the provider's account usage and invoices. The ledger cannot measure other credentials, provider-side billing changes, or costs from services outside the selected adapter.
