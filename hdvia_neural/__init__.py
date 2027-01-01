"""Small, offline multitask classifier. Importing this package starts no work."""

from pathlib import Path
from time import monotonic

from ._checkpoint import VERSION, Model, checksum, load_checkpoint, save, shapes
from ._data import HEADS, MAX_SAMPLES, features, normalized, split

__all__ = ("HEADS", "evaluate", "load_checkpoint", "predict", "train")


def _backend(name):
    if name == "cpu":
        import numpy

        return numpy
    if name == "cuda":
        try:
            import cupy

            if cupy.cuda.runtime.getDeviceCount() < 1:
                raise RuntimeError("Missing device")
            cupy.cuda.Device().synchronize()
        except Exception as exc:
            raise RuntimeError(
                "CUDA training requires compatible CuPy and NVIDIA hardware"
            ) from exc
        return cupy
    raise ValueError("Backend must be cpu or cuda")


def _initial(labels, seed):
    import numpy as np

    rng = np.random.default_rng(seed)
    return {
        name: (
            rng.normal(0, (2 / sum(shape)) ** 0.5, shape).astype(np.float32)
            if name.startswith("W")
            else np.zeros(shape, dtype=np.float32)
        )
        for name, shape in shapes(labels).items()
    }


def _forward(xp, x, weights, head):
    hidden = xp.tanh(x @ weights["W"] + weights["b"])
    logits = hidden @ weights["W_" + head] + weights["b_" + head]
    exp = xp.exp(logits - logits.max(axis=1, keepdims=True))
    return hidden, exp / exp.sum(axis=1, keepdims=True)


def predict(model, head, *, text=None, pixels=None):
    """Return class advice only. Confidence is an uncalibrated softmax score."""
    import numpy as np

    if head not in model.meta["labels"]:
        raise ValueError("Head is unavailable")
    x = features([normalized(head, text, pixels)])
    _, scores = _forward(np, x, model.arrays, head)
    if not np.isfinite(scores).all():
        raise ValueError("Invalid prediction")
    idx = int(np.argmax(scores[0]))
    return {
        "head": head,
        "label": model.meta["labels"][head][idx],
        "confidence": float(scores[0, idx]),
        "advisory_only": True,
    }


def _step(xp, weights, head, x, y, rate):
    # Cross-entropy derivative, then backpropagate into the shared hidden layer.
    hidden, delta = _forward(xp, x, weights, head)
    delta[xp.arange(len(y)), y] -= 1
    delta /= len(y)
    back = (delta @ weights["W_" + head].T) * (1 - hidden * hidden)
    weights["W_" + head] -= rate * (hidden.T @ delta)
    weights["b_" + head] -= rate * delta.sum(axis=0)
    weights["W"] -= rate * (x.T @ back)
    weights["b"] -= rate * back.sum(axis=0)


def _scores(model, data):
    import numpy as np

    by_head = {}
    for head, (x, y) in data.items():
        passed, loss = 0, 0.0
        for i in range(0, len(y), 128):
            targets = y[i : i + 128]
            _, scores = _forward(np, x[i : i + 128], model.arrays, head)
            if not np.isfinite(scores).all():
                raise ValueError("Invalid validation scores")
            passed += int((scores.argmax(axis=1) == targets).sum())
            prob = scores[np.arange(len(targets)), targets]
            loss -= float(np.log(np.clip(prob, 1e-30, 1)).sum(dtype=np.float64))
        by_head[head] = {
            "cases": len(y),
            "passed": passed,
            "accuracy": passed / len(y),
            "loss": loss / len(y),
        }
    cases = sum(row["cases"] for row in by_head.values())
    passed = sum(row["passed"] for row in by_head.values())
    return {
        "cases": cases,
        "passed": passed,
        "accuracy": passed / cases,
        "macro_accuracy": sum(r["accuracy"] for r in by_head.values()) / len(by_head),
        "loss": sum(r["loss"] * r["cases"] for r in by_head.values()) / cases,
        "by_head": by_head,
    }


def evaluate(model, test_rows):
    """Score previously unseen examples. Scores refer to class labels only."""
    data, _, _, digest = split(
        test_rows,
        labels=model.meta["labels"],
        forbidden=model.meta["train_seen"] + model.meta["dev_seen"],
    )
    return {**_scores(model, data), "suite_digest": digest, "release_authorized": False}


def _rank(metrics):
    return metrics["macro_accuracy"], -metrics["loss"]


def _epoch(xp, model, train_data, epoch, deadline):
    import numpy as np

    config = model.meta["config"]
    batch_size = config["batch_size"]
    rng = np.random.default_rng([config["seed"], epoch])
    schedule = []
    for head, (_, y) in train_data.items():
        order = rng.permutation(len(y))
        schedule.extend((head, order[i : i + batch_size]) for i in range(0, len(y), batch_size))
    rng.shuffle(schedule)
    weights = {k: xp.asarray(v.copy()) for k, v in model.arrays.items()}
    for head, positions in schedule:
        if monotonic() >= deadline:
            return None
        x, y = train_data[head]
        _step(
            xp,
            weights,
            head,
            xp.asarray(x[positions]),
            xp.asarray(y[positions]),
            config["learning_rate"],
        )
        if xp is not np:
            xp.cuda.get_current_stream().synchronize()
    if xp is not np:
        weights = {k: xp.asnumpy(v) for k, v in weights.items()}
    return Model(weights, {**model.meta, "epoch": epoch})


def train(
    train_rows,
    validation_rows,
    directory,
    *,
    epochs=10,
    backend="cpu",
    resume=False,
    seed=2027,
    batch_size=32,
    learning_rate=0.2,
    max_seconds=None,
    patience=0,
    initial_checkpoint=None,
):
    """Train to a total epoch count. Interrupted epochs are replayed on resume.

    max_seconds is a soft local limit checked between minibatches. It does not
    stop rented infrastructure. Existing runs require explicit resume=True.
    """
    import fcntl

    import numpy as np

    start = monotonic()
    if resume and initial_checkpoint is not None:
        raise ValueError("Resume and warm start are distinct operations")
    if (
        type(epochs) is not int
        or not 1 <= epochs <= 10_000
        or type(seed) is not int
        or not 0 <= seed < 2**32
        or type(batch_size) is not int
        or not 1 <= batch_size <= 1024
        or type(patience) is not int
        or not 0 <= patience <= 10_000
        or type(learning_rate) not in (float, int)
        or not 0 < learning_rate <= 1
        or type(resume) is not bool
        or (
            max_seconds is not None
            and (type(max_seconds) not in (float, int) or not 0 < max_seconds <= 31 * 86400)
        )
    ):
        raise ValueError("Invalid training configuration")
    deadline = start + max_seconds if max_seconds is not None else float("inf")
    xp = _backend(backend)
    train_data, labels, train_seen, train_digest = split(train_rows)
    valid, _, dev_seen, dev_digest = split(
        validation_rows, labels=labels, forbidden=train_seen, validation=True
    )
    config = {
        "backend": backend,
        "seed": seed,
        "batch_size": batch_size,
        "learning_rate": float(learning_rate),
        "train_digest": train_digest,
        "validation_digest": dev_digest,
        "numpy": np.__version__,
        "backend_version": xp.__version__,
    }
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    best_file = directory / "best.npz"
    last_file = directory / "latest.npz"
    with (directory / ".train.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if resume:
            current = load_checkpoint(last_file)
            if (
                current.meta["config"] != config
                or current.meta["labels"] != labels
                or current.meta["epoch"] > epochs
            ):
                raise ValueError("Resume requires identical splits and training configuration")
            best = load_checkpoint(best_file) if best_file.exists() else None
            if best is not None and (
                best.meta["config"] != config
                or best.meta.get("parent") != current.meta.get("parent")
                or best.meta["epoch"] != best.meta["best_epoch"]
                or any(
                    best.meta[key] != current.meta[key]
                    for key in ("labels", "train_seen", "dev_seen")
                )
                or (
                    best.meta["epoch"] == current.meta["epoch"]
                    and checksum(best.arrays, best.meta) != checksum(current.arrays, current.meta)
                )
            ):
                raise ValueError("Checkpoint pair belongs to different runs")
            if best is None or best.meta["epoch"] < current.meta["best_epoch"]:
                # Crash between writing latest.npz and replacing best.npz.
                if current.meta["best_epoch"] != current.meta["epoch"]:
                    raise ValueError("Prior best checkpoint is missing")
                best = current
                save(best, best_file)
            if best.meta["epoch"] != current.meta["best_epoch"]:
                raise ValueError("Checkpoint pair does not match")
        else:
            if last_file.exists() or best_file.exists():
                raise FileExistsError("Use another directory or explicitly resume this run")
            parent = None
            if initial_checkpoint is None:
                arrays = _initial(labels, seed)
            else:
                initial = load_checkpoint(initial_checkpoint)
                if initial.meta["labels"] != labels:
                    raise ValueError("Warm start requires identical heads and classes")
                train_seen.update(initial.meta["train_seen"])
                dev_seen.update(initial.meta["dev_seen"])
                if train_seen & dev_seen:
                    raise ValueError("Training and validation overlap across generations")
                if max(len(train_seen), len(dev_seen)) > MAX_SAMPLES * 3:
                    raise ValueError("Pilot split history capacity reached")
                arrays = initial.arrays
                parent = checksum(arrays, initial.meta)
            current = Model(
                arrays,
                {
                    "version": VERSION,
                    "labels": labels,
                    "config": config,
                    "epoch": 0,
                    "best_epoch": 0,
                    "parent": parent,
                    "train_seen": sorted(train_seen),
                    "dev_seen": sorted(dev_seen),
                },
            )
            current.meta["initial_validation"] = _scores(current, valid)
            best = current
            save(current, last_file)
            save(best, best_file)
        best_score = _scores(best, valid)
        stop = "epochs"
        for epoch in range(current.meta["epoch"] + 1, epochs + 1):
            if patience and current.meta["epoch"] - best.meta["epoch"] >= patience:
                stop = "early_stopping"
                break
            candidate = _epoch(xp, current, train_data, epoch, deadline)
            if candidate is None or monotonic() >= deadline:
                stop = "deadline"
                break
            score = _scores(candidate, valid)
            if monotonic() >= deadline:
                stop = "deadline"
                break
            if _rank(score) > _rank(best_score):
                best, best_score = candidate, score
                candidate.meta["best_epoch"] = epoch
            save(candidate, last_file)
            if best is candidate:
                save(candidate, best_file)
            current = candidate
            if monotonic() >= deadline:
                stop = "deadline"
                break
        digest = checksum(best.arrays, best.meta)
        finished = monotonic()
        return {
            "version": VERSION,
            "backend": backend,
            "epochs_completed": current.meta["epoch"],
            "best_epoch": best.meta["epoch"],
            "stop_reason": "deadline" if finished >= deadline else stop,
            "heads": sorted(labels),
            "parameters": sum(a.size for a in current.arrays.values()),
            "weight_bytes": sum(a.nbytes for a in current.arrays.values()),
            "initial_validation": current.meta["initial_validation"],
            "validation": best_score,
            "train_digest": train_digest,
            "validation_digest": dev_digest,
            "parent": current.meta["parent"],
            "best_digest": digest,
            "elapsed_seconds": finished - start,
            "release_authorized": False,
        }
