# Independent Adaptive Intelligence — foundation proposal

Status: design only; no runtime activation or release authorization.

## Architecture
One logical core, shared versioned knowledge, capability routing, independent evaluation. Reuse the existing orchestrator, engines and process registry rather than duplicate them. Seven layers: perception, core, adaptive routing, specialist capabilities, memory, scheduling, evaluation/evolution. Workers support the core; they do not independently publish claims.

## Capability inventory (target, not acceptance)
- Cognition: recognition, language, semantics, context, reasoning, planning.
- Heritage: history, culture, religion, beliefs, people, heritage.
- Environment: geography, boundaries, weather, climate, routing, nature.
- Tourism: journeys, narration, food, festivals, services, risk/alternatives.
- Knowledge: images, audio, video, relationships, memory, research.
- Improvement: learning, evaluation, critique, optimization, recovery, evolution.

## Implementation order
1. Inventory existing modules and map all 28 canonical process IDs without renumbering. Distinguish implemented, partial and held capabilities.
2. Measure baseline using fixed datasets and identical resource limits.
3. Extend existing request routing with bounded capability selection and evidence-aware escalation; preserve provider permissions and existing stop gates.
4. Improve entity, temporal and spatial retrieval using existing storage; keep provenance and version history.
5. Add bounded scheduling and deduplication only where absent; prioritize interactive workloads.
6. Evaluate independently on held-out cases, including weather, routes and religion. Preserve uncertainty and freshness. No automatic promotion of unverified claims.

## Acceptance
Compare baseline and candidate on identical inputs: accuracy, evidence support, false verification, p50/p95 latency, compute and database cost per task, duplicate work, regression, coverage and recovery. Targets: accuracy >95% on independent evaluation, zero false verification in acceptance sample, no new critical regressions, no required external model API. Performance targets are hypotheses, not measured results. No new paid services, production changes, permission changes or automatic code deployment. Existing holds remain effective. Model-free language generation has limitations; do not claim neural-model parity.

## Implementation checkpoint, 2027-01-01

The sections above record the initial design. The integration candidate uses
the existing request orchestrator and the following concrete path.

| Layer | Runtime or offline boundary |
| --- | --- |
| Perception | The conversation adapter obtains subjects, intents and explicit tour markers once. |
| Core | The orchestrator builds a single request policy, including a fallback when contextual planning fails. |
| Adaptive routing | The HTTP adapter consumes the same decision. The local IAI review records bounded capabilities and freshness requirements. |
| Specialists | Destination, heritage and travel handlers retain their own evidence and provider checks. Consecutive road legs share a time budget. |
| Memory | Reviewed answers use existing identity, revision and citation checks. A local training file has no publishing authority. |
| Scheduling | The canonical registry owns all 28 IDs. The offline pilot checks resources before training. |
| Evaluation | Existing cognitive control, improvement review and independent grading stay in place. No automatic promotion occurs. |

The inventory in iai_core.py maps six regions and 36 proposed capabilities.
It does not certify coverage. IDs 11 through 17 keep their separate product
responsibilities. IDs 27 and 28 remain planning functions. A request review
does not start any background job. See hdvia_neural/README.md for the small
six-output classifier, CPU demonstration and limits. Model weights and training
files stay outside web deployments. Live weather, route freshness, long-form
narration, broad knowledge coverage and GPU cost require separate evaluation.

## Seventh neural capability — metacognitive review (offline candidate)

This is an additive adapter within layer 7 (evaluation/evolution), consuming
the frozen shared representation and structured claim-review signals.
Recommendations can inform layers 3 and 6 in a future gated integration.
It does not introduce a seventh region, a separate brain, a new process ID,
a worker that can publish, or a change to the six-output checkpoint format.

Research direction (not reproductions of the cited models): Self-RAG
(https://openreview.net/forum?id=hSyW5go0v8), semantic entropy
(https://doi.org/10.1038/s41586-024-07421-0), evidence-grounded reasoning
(https://aclanthology.org/2026.acl-long.1492/), and evidence-aligned entity
verification (https://aclanthology.org/2026.findings-acl.1477/).
The adapter measures uncertainty over action scores, **not** semantic entropy
over generated answers. Its temperature and selective threshold are empirical,
not a formal conformal guarantee.

- `hdvia_neural/metacognition.py`: frozen representation, per-claim signals,
  seven review actions, independent hard holds, calibrated selective readiness,
  local bounded checkpoint and evaluation. Permission and freshness are explicit.
  A READY_REVIEW result is advisory, never VERIFIED or publication permission.
- `hdvia_neural/metacognition_cli.py`: train/calibrate/test on locally reviewed
  JSONL, with disjoint IDs, canonical questions and upstream source groups.
  The source group must identify the actual common source/entity/event family,
  including paraphrases. Exact split checks do not detect every semantic leak.
- `hdvia_neural/metacognition_demo.py`: synthetic local smoke demonstration,
  no network or external API. This only tests mechanics; the deterministic
  guard is a mandatory baseline.

Run the demo in a new private local directory:

```sh
python -m hdvia_neural.metacognition_demo /tmp/hdvia-new-meta-run
```

To fit against an existing compatible six-head checkpoint, supply three
separate independently reviewed, private datasets. One JSONL row has this shape
(synthetic example, not an approved factual claim):

```json
{"id":"example-1","group":"source-family-1","target":"RESEARCH_MISSING","observation":{"question":"Sample question","claims":[{"status":"MISSING","independent_sources":0,"dynamic":false,"fresh":false}],"scope_ok":true,"retrieval_ok":true,"rights_ok":true}}
```

```sh
python -m hdvia_neural.metacognition_cli --base /private/best.npz \
  --train /private/train.training.jsonl --calibration /private/cal.training.jsonl \
  --test /private/test.training.jsonl --out /private/meta.training.json
```

Before any runtime promotion: build a real reviewed bilingual claim/evidence
dataset, independently hold out sources/entities/time, compare the rules-only
baseline, six-head baseline, and combined candidate on identical cases; include
false support, misleading context, outdated local administration, conflicting
sources, operational travel information, and missing evidence. Measure coverage,
wrong readiness, calibrated risk, accuracy, p95 latency, memory and cost.
A candidate must beat the relevant baseline on useful held-out decisions,
preserve scope/freshness rules and the six existing outputs, pass the existing
release gates, and retain rollback. Do not use synthetic accuracy for release
or training-campaign acceptance. The CPU adapter is not the target-scale neural
model; transfer to a larger compatible backbone requires separately validated
representation, weights and benchmarks. Do not publish private data, learned
weights or review receipts to GitHub. No automatic dispatch or release.

### CPU upgrade and explicit shadow connection

The CPU upgrade extends the adapter to three correlated warm-start heads
(6,453 adapter parameters for the current dimensions). The previous
2,151-parameter snapshot and frozen six-head model are never overwritten.
Each member inherits split history; calibration and held-out cases must be
new groups. Ready-to-review needs unanimous calibrated readiness and no
hard hold. Other disagreements abstain when the hard guard has no decision.
The review plan retains all concurrent deficiencies, not only the first
blocker. Consensus is not independent source evidence.

```sh
python -m hdvia_neural.metacognition_cpu_cli \
  --base /private/base-best.npz --prior /private/prior.training.json \
  --out /private/new-cpu-run --synthetic
```

For independently reviewed and rights-cleared data, replace `--synthetic`
with `--train`, `--calibration`, and `--test` JSONL files following the
review schema above. Do not use release acceptance inputs, pending research
receipts, or customer conversations. Keep the original base and prior
checkpoint with the new member files in private storage.

The explicit offline connection is
`SelfEvaluationEngine.evaluate_metacognition(result, question=..., base=...,
candidates=..., review=...)`. It calls the existing evaluation and
`cognitive_evidence_bridge.typed_review` without replacing them. The local
caller must supply independent review metadata: booleans `rights_ok`,
`retrieval_ok`, `scope_ok`, `dynamic`, `fresh`, `passed`, and a
`source_families` mapping from `entity_id|topic_id` to reviewed independent
family count. Missing permissions, missing family evidence, partial scope
and absent independent review remain holds. Traceability is not proof of
truth; no inferred approval from URLs or published-sounding claims.
The output is a separate advisory review, not a modified answer or
official quality score. The ordinary evaluation path is unchanged.

The shadow connection is **not** a deployed endpoint or a scheduled worker.
Neural files stay excluded by the existing Vercel configuration; the
offline worker must explicitly load the private checkpoints and invoke this
method. Existing stop, publication, queue, and release gates remain
authoritative. Require a real, independently reviewed benchmark and
full CI before an operational rollout.

## Four additional CPU specialist capabilities (offline experiment)

The four heads share one new trainable trunk (3,708 parameters including
the heads) on top of the frozen six-head representation. The metacognition
adapter and its checkpoints remain separate, unchanged. There is no change
to the original six regions, 28 process IDs or existing web inference. This
is a local pilot of mechanisms, **not** four production foundation models.

| Specialist | Research direction | CPU implementation | Existing review lane |
| --- | --- | --- | --- |
| Source discovery | Multilingual hybrid retrieval (BGE-M3, https://arxiv.org/abs/2402.03216); language-agnostic reranking (ACL 2026, https://aclanthology.org/2026.acl-long.338/) | Actual hashed lexical/shared-representation pair features and learned rerank, explicit access/rights/scope filters, family deduplication | 01–04, 06–07 |
| Audio | Multilingual speech adaptation and acoustic augmentation (Vietnamese-English Whisper study, https://ieeexplore.ieee.org/abstract/document/11695357) | PCM 16 kHz acoustic features, waveform clipping/noise/silence/speech-like diagnostic, explicit consent; no ASR, TTS, real voice collection or playback | 10, 19, 22 |
| Forecast | Probabilistic time series forecasting (Chronos-2, https://arxiv.org/abs/2610.41956) | Learned bounded residual over linear extrapolation, calibration selection versus persistence and linear baselines, empirical split residual interval | 08–10, 22 |
| UI | Browser perception/grounded tasks (CAP, https://arxiv.org/abs/2608.08392); Playwright accessibility (https://playwright.dev/docs/accessibility-testing) | Structured QA metrics and advisory defect classification; optional local Chromium fixtures, never auto-edit or deploy | 18–20, 25–26 |

No cited foundation-model weights were downloaded or reproduced. The CPU
pilot is an original compact supervised network. It cannot match or claim
parity with large pretrained retrieval, speech, forecasting or GUI agents.
The source ranker's family/permission data must come from the existing
reviewer; a high ranking is not source authorization. Audio diagnostic
labels use generated signals, not real speech. Forecast inputs are
normalized and equally spaced; uncertainty intervals are empirical,
not real-weather or operational safety assurances. The UI contrast check
is a simplified fixture threshold, not complete WCAG compliance or
approved design validation.

Run a fresh local synthetic pilot (no external API calls):
```sh
python -m hdvia_neural.four_capabilities_cli --base /private/base-best.npz \
  --out /private/four-new-run --epochs 180 --browser-fixtures
```
The optional browser test uses original local HTML fixtures, not the live site.
A browser failure is reported as unavailable, never a passing test.
The explicit local entry point is `iai_core.offline_specialist_review`;
inputs are already supplied to the appropriate head, no provider or queue
dispatch. Files and weights are excluded from the production deployment.
Use a separately reviewed private checkpoint with its matching base.
The demo creates artificial examples and distinct query/time-series groups;
repeated synthetic title patterns are not a true held-out source benchmark.
No synthetic case counts toward public acceptance or the national
million-case campaign. Before activation, require independently reviewed
real bilingual source relevance, consented speech quality and ASR accuracy,
past-only travel time series, PC/mobile/browser accessibility tests,
resource checks, release gates and rollback. Keep the existing rule-based
guards, and deploy only a demonstrably better independently tested capability.

### Bounded warm-start refinement R9

`hdvia_neural/four_refinement.py` and `four_refinement_cli.py` continue from
an existing compatible private specialist checkpoint. They preserve the
frozen base and prior weights, carry all earlier train/calibration group
fingerprints, train on new groups only, and separate development, calibration
and final test. The optimizer is AdamW with gradient clipping and a
within-question pairwise ranking term; the best development checkpoint is
preserved with early stopping. Source rank is evaluated per query group
rather than counting every lead as an independent user query.

The three-round local pilot uses harder generated source distractors with
overlapping source metadata, colored noise and clipping, mixed near-boundary
UI issues, and synthetic time-series disturbances. The final test is
generated only after model selection completes. The source titles and
signal generators are still artificial; this does not establish independent
real-world provenance, speech accuracy, or production performance.

```sh
python -m hdvia_neural.four_refinement_cli \
  --base /private/base-best.npz --prior /private/four.training.json \
  --out /private/four-refine-run --rounds 3 --epochs 180
```

The CLI deliberately permits only 1–3 rounds per invocation, retains
separate private snapshots, stops earlier if development classifier/rank
targets pass, and makes no promise of attaining 100% on a new independent
test. For another reviewed local synthetic run, use unused
`--first-round-id` values; do not train on a previously displayed test family.
The deterministic interface checker now preserves every measured defect
instead of just the highest-priority case. Neural discrepancies are
reported separately, never substituted for a missing measured defect,
and never authorize automatic UI changes. Forecast quality is measured
using MAE and empirical interval coverage, not classification accuracy.

No release authorization follows from a synthetic result, including 100%
policy coverage or ranking accuracy. Source rank is not source approval.
Audio checks remain input diagnostics, not Vietnamese/English ASR. No
new real browser or production test, verified training corpus, or
permanent CPU worker is supplied by this refinement.

### Unified offline CPU connection (eleven groups)

`hdvia_neural/iai_connection.py` supplies an explicitly opened, read-only
shadow session for the six existing heads plus metacognition, audio,
forecast, source discovery and interface evaluation. It maps each group
to existing IAI layers and process identifiers; it adds no process,
region, trigger or runtime configuration. The two private archives must
be pinned by independently recorded SHA-256 hashes and share the exact
frozen base bytes. Each member is integrity-checked before loading.
The session calls the existing local advisory interfaces; ordinary
request routing and evaluation remain unchanged. No weights are committed.

```sh
python -m hdvia_neural.iai_connection \
  --meta /private/HDVIA-Metacognition-CPU-R8-20270101.zip \
  --specialists /private/HDVIA-4-Nhom-Noron-CPU-R9-20270101.zip \
  --meta-sha256 <recorded-meta-archive-sha256> \
  --four-sha256 <recorded-specialist-archive-sha256>
```

This explicit CPU smoke exercise checks all eleven local review paths,
the existing 28-process registry and frozen base; the interface and source
heads cannot change UI, fetch sources, or approve records. No production
activation, release credit, external calls, data writes, background task,
or real-world quality qualification is implied by passing these tests.

### Controlled live-traffic shadow candidate

The web adapter can observe a sampled, authenticated, already-screened text
turn through `neural_runtime_shadow.observe_screened`. It must be explicitly
enabled by the operator, with operator-provided private archive paths and
trusted SHA-256 pins. Default is off; eligible sampling is capped at 5% and
recommended first trial is 1% in Preview. No questions, answers, account
identifiers, URLs or predictions are logged; only fixed group names and
technical counters. Every outcome is advisory; exceptions fail open to
the existing response and do not authorize data writes or releases.

A text turn exercises five text heads and metacognition, with no implied
source review permissions. Image, audio, forecast, source ranking and
interface assessment require their respective actual, validated input
contracts and are not counted as tested on these ordinary chat turns.
Vercel needs a separate private artifact delivery path before activation;
do not add archives, credentials or checkpoints to the public repository.
No deployment setting or automatic release gate is changed by this
candidate. Build and test the exact Preview before any production approval.

Use the isolated private SQL schema migration
`migrations/neural_private_inference_packs.sql` for compact content-addressed
inference packs; it grants no PUBLIC access. The runtime uses the existing
environment-specific database connection and reads only the exact
`HDVIA_NEURAL_PACK_SHA256` row, read-only with bounded timeouts and validation
of size/hash/array shape. Preview continues to use its separate QA database.
Full training archives and their split histories remain private and
unchanged; the compact pack may never be used for training. Cache one pack
per process with failure cooldown; no fetching on unsampled or disabled
requests. Keep runtime off until the exact Preview build has passed.
