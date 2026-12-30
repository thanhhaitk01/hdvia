# Adaptive training V2: verified retrieval and bounded live review

This change retains ATE V1's isolated durable queue and the existing authority,
STOP and deployment gates. A narrowly recognized presentation envelope may
retry the exact approved ledger question once, without inline research.
Only an unchanged, traceable current revision may replace an UNKNOWN answer.
Active production can additionally use a narrowly scoped exact, curated
stable-fact match after identity and authority confirmation. This is not fuzzy
matching, a knowledge publication path, or automatic code modification.

The existing Self-Update cron and identity remain unchanged. After the fixed
online review, the same authenticated workflow may request adaptive_review
against the exact deployed SHA, at most 12 stable approved ledger questions
per tick. Development and entity-separated acceptance are reported separately;
acceptance never enters the development worklist. STOP, ledger unavailable,
wrong SHA, invalid limits and busy locks fail closed. Remote artifacts expose
aggregate counts and receipt identity only. No raw questions or answers are
stored by this review. Existing candidate workflow retains its own rights and
publication review. A tick is a bounded review, not a persistent full-scale
production worker and not a source of automatic promotion.

## Local paired experiments (network blocked)

Pinned snapshot: 278 approved current revisions, 10,008 distinct case IDs.
Baseline PASS 2,470; V2 PASS 3,026. Development +460, acceptance +96,
zero PASS regressions, zero newly unmatched cases. All cases terminal;
these results do not mean that all 220 existing retrieval gaps are cleared.
A separate isolated active-mode comparison of 1,112 cases gained 264 PASS
without a regression. These are evaluation cases, not newly acquired facts.
Synthetic queue-only durability check: 1,000,000 queued, reopened with
1,000,000 intact, 10,000 synthetic acknowledgements; no answer engine calls.

Production conclusions require exact deployment identity, live receipts,
and externally authored independent evaluations for higher levels.
No changes to schedule, prices, publication governance or service permissions.
