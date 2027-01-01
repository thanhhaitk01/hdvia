# HDVIA offline neural experiment

This small supervised classifier has a shared 48-unit tanh layer and up to six
softmax outputs. It uses minibatch SGD with cross-entropy and trains the hidden
layer and class weights together. The input contains 512 hashed text features
(words, word pairs and character trigrams) and 192 RGB features, with the unused
part zeroed. Model outputs are advisory. Softmax scores are uncalibrated.

| Head | Example classification task |
| --- | --- |
| semantics | Religion or food topic |
| context | Repeat or change request |
| relations | Location or historical name query |
| routing | Weather, road route or itinerary request |
| language | Coach or on-site narration format |
| vision | Horizontal or vertical edge in a synthetic patch |

The six labels describe experiments. The example cannot generate a narration,
resolve the history of a conversation, identify places in real photographs,
find routes, or verify claims. It has 34,477 parameters with the example class
inventory. No HDVIA benchmark, release or hardware rental depends on its score.

## Reproduce on CPU

Use a Linux environment with Python 3.12 and NumPy. The web application does
not need NumPy for this experiment. Run from the repository root.

```bash
python -m unittest discover -s tests -p 'test_hdvia_neural.py'
python -m hdvia_neural.example /tmp/hdvia-samples.jsonl
```

The exporter creates a new file and refuses to overwrite previous data.
The following example trains on the same synthetic rows in memory. It leaves
no saved model outside the temporary directory.

```python
from tempfile import TemporaryDirectory
from pathlib import Path
from hdvia_neural import train, load_checkpoint, evaluate, predict
from hdvia_neural.example import examples

rows = list(examples())
fit, dev, test = ([r for r in rows if r["split"] == key]
                  for key in ("train", "validation", "test"))
with TemporaryDirectory() as directory:
    report = train(fit, dev, directory, epochs=30, patience=4)
    best = load_checkpoint(Path(directory) / "best.npz")
    print(report)
    print(evaluate(best, test))
    print(predict(best, "routing", text="Tuyến đường từ Huế tới Hội An"))
```

## Data boundaries

Only use labeled examples approved for local training. The caller handles rights,
privacy filtering, source verification and split assignment. Group paraphrases
and related records by the original source or conversation before splitting.
Raw input hashes can still reveal membership. Keep all checkpoints private.

* Supply a unique string `id`, a `group` string, the `head`, and a class `label`.
  Optional `split` must match the assigned train, validation or test partition.
  The caller may use additional metadata. Only text or pixels enter the model.
* Text length is limited to 4,096 characters. For context, include the previous
  conversation and current question in the input. Vision requires a flat
  `pixels` list with 192 integer channels in 0–255, ordered RGB by row.
* Training requires 2–256 classes per active head. Validation must cover all
  active heads. Keep independent tests separate from all training rounds.
  The trainer rejects cross-partition overlap of IDs, groups and canonical
  inputs. It cannot recognize every paraphrase or validate the truth of a label.
* This in-memory pilot accepts up to 50,000 cases in each partition. Each
  training and validation history is bounded to 150,000 distinct fingerprints.
  Benchmark large campaigns separately. The model does not implement the
  million-case QA workflow.

## Recovery and evaluation

Use a dedicated private directory per experiment. Local checkpoint files use
uncompressed NumPy arrays with shape, layout, finite value and checksum checks.
Load trusted local files only. There are two snapshots and one temporary write
of at most 32 MiB each. A hard process kill may leave a temporary file.

* `latest.npz` contains the last complete epoch. `resume=True` continues to the
  total target `epochs` on identical ordered data, backend, library versions,
  seed, learning rate and batch size. An incomplete epoch is replayed.
* `best.npz` preserves the highest mean per-head validation accuracy, breaking
  ties by lower overall validation loss. Epoch zero is eligible. Use
  `patience` for early stopping. A regression can leave the best snapshot
  unchanged even when the latest snapshot advances.
* Use `initial_checkpoint=previous_best` with a new output directory to reuse
  matching heads and class vocabularies. Each new round inherits the prior
  training and validation fingerprints. Keep the previous generation intact.
  A separate reviewer must compare held-out results and existing HDVIA gates.
  No code here publishes or switches the live model.
* CPU is the default. The optional `backend="cuda"` path needs a matching CuPy
  installation and an NVIDIA device. It fails on unavailable hardware and
  remains unvalidated on a physical GPU. It runs minibatches on the device and
  evaluates on CPU. The `max_seconds` limit applies per call and is checked
  between minibatches. The host must enforce cumulative budgets and terminate
  rental billing. A training time limit alone cannot do that.

## Run with resource checks and a private result

Create a dedicated local parent folder. Use a fresh run directory per generation.

```bash
mkdir -m 700 hdvia-runs
python -m hdvia_neural.example hdvia-runs/demo.training.jsonl
python -m hdvia_neural.pilot hdvia-runs/demo.training.jsonl hdvia-runs/run-01 --seconds 60 --epochs 30
```

The pilot checks for 100 MiB of checkpoint headroom and includes previous
runs in the private parent directory quota. It writes locally and has no Neon
client. Only the synthetic demonstration scores its test split automatically.
Reviewed inputs require a separate decision and `--score-once`. Keep the final
acceptance set outside all training jobs. Resume an interrupted run with
`--resume`, the same input and the same target epoch count. A new run can
inherit a completed selection within the same campaign and data source through
`--initial-checkpoint hdvia-runs/run-01/best.npz`. See the
[operating guide](CAMPAIGN.md) for split protections, one-time review,
cumulative storage limits and the separate CPU comparison classifier.

Each line in the example shows the exact schema. Production campaign questions,
stored conversations, user details, source credentials and acceptance cases
are excluded. Review training rights, strip personal information and group
related examples by source before exporting. The local format checks are
only a first pass. For curated data use `source` equal to `reviewed` and pass
`--approved-digest` with the SHA-256 of the separately reviewed file. A digest
only detects a change. The operator is responsible for the actual review.

The optional CUDA path requires an existing CuPy-compatible environment, an
external benchmark and a separately enforced shutdown at the provider. It
does not reserve infrastructure or shut down the machine. The budget file
passed to `--budget` is a local JSON object. Use integer costs in the same
unit for `month_limit`, `reserved` (including all planned non-compute expenses),
`spent` (prior compute charges), `fixed_fees` (including taxes, storage and
transfer for this run) and `hourly`. Specify the provider billing quantum
`billing_seconds` and positive `shutdown_seconds` covering provisioning,
validation, checkpointing and shutdown. Confirm `benchmarked` and `provider_stop`
only when independently established. These declarations are operator inputs.
Refresh external spending and verify the provider cap on every resume.
The estimate covers one invocation. Local monthly holds also include prior
attempts and their fixed fees in this campaign. Count spending outside these
holds in `spent`. The pilot never changes web inference.
