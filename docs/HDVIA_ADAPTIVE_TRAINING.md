# HDVIA adaptive training engine — supervised trial

This is the first operational isolated training worker, not release approval, a new live
scheduler, a model weight trainer, or permission to modify public knowledge. It reuses the
native ConversationIntelligenceEngine, approved ledger revision and citation validation
(`learning_recheck.traceable`), the Self-QA network sandbox and atomic checkpoint writer,
the existing LearningPriorityEngine, and the independently authored GuideCurriculum
rubric and receipt chain. It does not change the 28 process registry or its ownership.

## Operation

An operator supplies a local JSON list of currently approved public claim revisions and
an exact target commit SHA. Never include user histories, credentials, candidate facts or
production database connections. The runner pins the snapshot, templates, trainer content
and target revision, and validates each case. Run from the matching checked-out revision:

```sh
python -m qa.adaptive_training --snapshot /secure/approved-claims.json \
  --target-sha EXACT_40_HEX_SHA --checkpoint /secure/training.sqlite \
  --output /secure/training-report.json --max-cases 10000 --max-seconds 300
```

The operator may resume the identical command with the same checkpoint or start bounded
workers in separate processes, using distinct report paths. The queue serializes short
admission/commit transactions, not engine evaluation. Leases fence stale results, retry
attempts are bounded, and an explicit stop environment variable
`HDVIA_ADAPTIVE_TRAINING_STOP=1` prevents new starts/commits in that worker. The web
automation STOP remains unchanged and is forced on within the isolated evaluator.
Never launch this entry point inside Vercel's web process. No schedule has been added.

SQLite is the tested local durable single-host backend. The PostgreSQL backend requires
a separately provisioned **isolated** database named `hdvia_training_*`, an explicit
`HDVIA_TRAINING_ISOLATED_DB=1`, and a scoped `HDVIA_TRAINING_PG_DSN`; use
`--postgres-isolated`. The owner must provision the isolated database before use.
No production Neon migration, new database, credential, grant or persistent service is
created by this change. PostgreSQL 16/18 are checked with disposable CI services.

## Learning and validation

- Entity-disjoint development and acceptance cohorts. The same entity cannot be used to
  select a policy and certify it in the same trial; variants are not independent facts.
- Adaptive priority combines weak-result rate and measured gain with exploration and a
  mild preference for simpler tasks. Every fifth development admission favors coverage.
- The native lane currently has **four** measured difficulty levels (plain, orthographic
  variations, guide context, citation context). There are four finite *candidate*
  presentation normalizations. Trials retain paired strict grades and may select a
  frozen policy only after diverse development gains with no regression, engine errors
  or newly unmatched definitive answers.
- Acceptance cannot change the frozen policy. A candidate can be recommended for
  independent review only after complete held-out execution, sufficient distinct
  entities, gains and zero regression/new unmatched verification/errors. The learner
  never promotes itself to web runtime. An UNKNOWN response can be correct under STOP.
- Capability assessment uses a conservative per-domain Wilson lower confidence bound
  on distinct entities, not merely counts of near-duplicate questions. A sparse or
  failed cell blocks a supported level; levels 5–10 and whole-system ability are not
  inferred from these native claim exercises.
- Existing authored curriculum supports broader reasoning, conversation, history/culture/
  geography, narration, tour operations, incidents, multimodal and evidence security.
  Supply `--authored-curriculum` (JSON {version, rows} matching GuideCurriculum) and
  `--authored-checkpoint` together. `--max-authored-batches` bounds additional work.
  The existing rubric verifies family/template/fixture/shape disjointness and exact batch
  receipts, including on resume; no authored acceptance results feed policy selection.
- Development failures generate a bounded, ranked **existing retrieval review** packet
  via the existing LearningPriorityEngine, not a new candidate/source collection request:
  the target fact is already approved. No live writes, paid calls or claim promotions.

## Scaling and limitations

The database can be seeded in small transactions and the worker can resume with the
same pinned inputs. Distinct work is limited by legitimate, deduplicated claim/template
and authored case material. Do not generate meaningless variants to reach a target count.
Workers have explicit time/attempt/case caps, respecting platform quotas and web capacity.
No 24/7 service, automatic model training, nationwide factual coverage, million-case
end-to-end throughput, automatic patch/deployment, or levels 5–10 are asserted by this
implementation. Measure throughput and capacity separately before increasing load.
