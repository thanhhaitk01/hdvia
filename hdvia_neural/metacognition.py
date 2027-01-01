"""Offline additive head for evidence review, not a truth verifier or publisher.

Structured claim statuses must come from the existing evidence reviewer. The
network recommends next actions; the non-neural guard always has precedence.
No imports, fit, or prediction trigger retrieval, jobs, or production writes.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json
import os
from tempfile import NamedTemporaryFile

import numpy as np

from ._checkpoint import Model, checksum
from ._data import HIDDEN, HEADS, encode, features, normalized

ACTIONS = (
    "READY_REVIEW", "RESEARCH_MISSING", "CHECK_CONFLICT", "REFRESH_DYNAMIC",
    "CLARIFY_SCOPE", "RETRY_RETRIEVAL", "HOLD_RIGHTS",
)
VERSION = "hdvia-metacognition-adapter-v1"
MAX_ROWS = 10_000
MAX_BYTES = 8 * 1024 * 1024
N_SIGNALS = 11
UNITS = 32


@dataclass(frozen=True)
class Claim:
    status: str
    independent_sources: int
    dynamic: bool = False
    fresh: bool = False


@dataclass(frozen=True)
class Observation:
    question: str
    claims: tuple
    scope_ok: bool = False
    retrieval_ok: bool = False
    rights_ok: bool = False  # Explicit rights approval is required.


@dataclass(frozen=True)
class Case:
    id: str
    group: str
    observation: Observation
    target: str


@dataclass(frozen=True)
class Candidate:
    base_digest: str
    weights: tuple
    temperature: float
    ready_threshold: float | None
    seen: frozenset


def _validate(obs):
    if not isinstance(obs, Observation):
        raise ValueError("Expected a structured observation")
    q = normalized("semantics", obs.question, None)
    if (
        not isinstance(obs.claims, tuple) or not 1 <= len(obs.claims) <= 128
        or any(type(x) is not bool for x in (obs.scope_ok, obs.retrieval_ok, obs.rights_ok))
    ):
        raise ValueError("Invalid observation")
    for c in obs.claims:
        if (
            not isinstance(c, Claim) or c.status not in ("SUPPORTED", "MISSING", "CONFLICT")
            or type(c.independent_sources) is not int or not 0 <= c.independent_sources <= 100
            or type(c.dynamic) is not bool or type(c.fresh) is not bool
        ):
            raise ValueError("Invalid claim")
    return q


def guard(obs):
    """Hard hold based on upstream review metadata; None is NOT verification."""
    _validate(obs)
    if not obs.rights_ok:
        return "HOLD_RIGHTS"
    if not obs.scope_ok:
        return "CLARIFY_SCOPE"
    if not obs.retrieval_ok:
        return "RETRY_RETRIEVAL"
    if any(c.status == "CONFLICT" for c in obs.claims):
        return "CHECK_CONFLICT"
    if any(c.dynamic and not c.fresh for c in obs.claims):
        return "REFRESH_DYNAMIC"
    if any(c.status != "SUPPORTED" or c.independent_sources < 1 for c in obs.claims):
        return "RESEARCH_MISSING"
    return None


def _signals(obs):
    claims = obs.claims
    n = len(claims)
    return [
        float(obs.scope_ok), float(obs.retrieval_ok), float(obs.rights_ok),
        min(n, 16) / 16,
        sum(c.status == "SUPPORTED" for c in claims) / n,
        sum(c.status == "MISSING" for c in claims) / n,
        sum(c.status == "CONFLICT" for c in claims) / n,
        sum(c.dynamic for c in claims) / n,
        sum(c.dynamic and not c.fresh for c in claims) / n,
        sum(c.independent_sources == 0 for c in claims) / n,
        min(min(c.independent_sources for c in claims), 4) / 4,
    ]


def _base_digest(base):
    if not isinstance(base, Model) or set(base.meta.get("labels", ())) != set(HEADS):
        raise ValueError("A compatible six-head checkpoint is required")
    if not all(np.isfinite(a).all() for a in base.arrays.values()):
        raise ValueError("Non-finite base checkpoint")
    return checksum(base.arrays, base.meta)


def _matrix(base, observations):
    q = [_validate(o) for o in observations]
    hidden = np.tanh(features(q) @ base.arrays["W"] + base.arrays["b"])
    signals = np.asarray([_signals(o) for o in observations], dtype=np.float32)
    return np.concatenate((hidden, signals), axis=1)


def _digest(kind, value):
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise ValueError("Invalid case ID/group")
    return sha256(encode([kind, value.strip().casefold()])).hexdigest()


def _split(base, cases, forbidden=()):
    if not isinstance(cases, (list, tuple)) or not 1 <= len(cases) <= MAX_ROWS:
        raise ValueError("Invalid split size")
    seen, ids, questions, labels, obs = set(), set(), set(), [], []
    forbidden = set(forbidden)
    for case in cases:
        if not isinstance(case, Case) or case.target not in ACTIONS:
            raise ValueError("Invalid labeled case")
        q = _validate(case.observation)
        i, g, v = (_digest("id", case.id), _digest("group", case.group), _digest("question", q))
        if i in ids or v in questions or {i, g, v} & forbidden:
            raise ValueError("Duplicate case or cross-split leakage")
        # Contradictory labels must never override a hard hold. Other labels
        # can express a more cautious independently reviewed action.
        hold = guard(case.observation)
        if hold is not None and case.target == "READY_REVIEW":
            raise ValueError("Label attempts to bypass a hard hold")
        ids.add(i)
        questions.add(v)
        seen.update((i, g, v))
        labels.append(ACTIONS.index(case.target))
        obs.append(case.observation)
    return _matrix(base, obs), np.asarray(labels), frozenset(seen)


def _softmax(logits, temperature=1.0):
    scaled = logits / temperature
    exp = np.exp(scaled - scaled.max(axis=1, keepdims=True))
    return exp / exp.sum(axis=1, keepdims=True)


def _forward(weights, x):
    w, b, v, c = weights
    h = np.tanh(x @ w + b)
    return h, h @ v + c


def calibrate(logits, labels):
    """Empirical selective calibration, not a conformal coverage guarantee."""
    if (
        logits.ndim != 2 or logits.shape[1] != len(ACTIONS)
        or labels.shape != (len(logits),) or not len(logits)
        or not np.isfinite(logits).all()
        or not np.issubdtype(labels.dtype, np.integer)
        or not ((0 <= labels) & (labels < len(ACTIONS))).all()
    ):
        raise ValueError("Invalid calibration inputs")
    grid = (.5, .75, 1., 1.5, 2., 3., 5.)
    def nll(t):
        prob = _softmax(logits, t)
        return -float(np.log(np.clip(prob[np.arange(len(labels)), labels], 1e-12, 1)).mean())
    t = min(grid, key=nll)
    p = _softmax(logits, t)
    ready = ACTIONS.index("READY_REVIEW")
    for threshold in (.5, .6, .7, .8, .9, .95, .99):
        mask = (p.argmax(axis=1) == ready) & (p[:, ready] >= threshold)
        if int(mask.sum()) >= 16 and not (labels[mask] != ready).any():
            return t, threshold
    return t, None


def fit(base, training, calibration, *, epochs=100, seed=2027, initial=None):
    """Freeze the six-head representation; optimize only the small adapter."""
    digest = _base_digest(base)
    if type(epochs) is not int or not 1 <= epochs <= 300:
        raise ValueError("Invalid epoch budget")
    prior_seen = frozenset()
    if initial is not None:
        _compatible(base, initial)
        prior_seen = initial.seen
    x, y, train_seen = _split(base, training, prior_seen)
    z, labels, cal_seen = _split(base, calibration, prior_seen | train_seen)
    if set(y) != set(range(len(ACTIONS))) or set(labels) != set(range(len(ACTIONS))):
        raise ValueError("All action types required in both splits")
    rng = np.random.default_rng(seed)
    weights = (
        rng.normal(0, .12, (HIDDEN + N_SIGNALS, UNITS)).astype(np.float32),
        np.zeros(UNITS, dtype=np.float32),
        rng.normal(0, .12, (UNITS, len(ACTIONS))).astype(np.float32),
        np.zeros(len(ACTIONS), dtype=np.float32),
    )
    if initial is not None:
        # Never modify the inherited snapshot. Recalibrate on new groups.
        weights = tuple(w.copy() for w in initial.weights)
    w, b, v, c = weights
    for _ in range(epochs):
        order = rng.permutation(len(y))
        for start in range(0, len(y), 64):
            batch = order[start:start+64]
            data = x[batch]
            h, logits = _forward(weights, data)
            delta = _softmax(logits)
            delta[np.arange(len(batch)), y[batch]] -= 1
            delta /= len(batch)
            back = (delta @ v.T) * (1 - h*h)
            v -= .15 * (h.T @ delta)
            c -= .15 * delta.sum(axis=0)
            w -= .15 * (data.T @ back)
            b -= .15 * back.sum(axis=0)
    t, threshold = calibrate(_forward(weights, z)[1], labels)
    if _base_digest(base) != digest:
        raise ValueError("Base changed during fit")
    return Candidate(digest, weights, t, threshold, prior_seen | train_seen | cal_seen)


def decide(obs, probabilities, threshold):
    """No decision permits publication, even at perfect model confidence."""
    hold = guard(obs)
    if set(probabilities) != set(ACTIONS):
        raise ValueError("Invalid action scores")
    p = np.asarray([probabilities[a] for a in ACTIONS], dtype=np.float64)
    if not np.isfinite(p).all() or (p < 0).any() or not np.isclose(p.sum(), 1):
        raise ValueError("Invalid probability distribution")
    if threshold is not None and not (.5 <= threshold <= 1):
        raise ValueError("Invalid threshold")
    raw = ACTIONS[int(p.argmax())]
    action = hold or raw
    if not hold and raw == "READY_REVIEW" and (threshold is None or p.max() < threshold):
        action = "ABSTAIN"
    return {
        "action": action,
        "raw_action": raw,
        "score": float(p.max()),
        "action_entropy": -float(np.sum(p * np.log(np.clip(p, 1e-12, 1)))),
        "hard_hold": hold,
        "advisory_only": True,
        "release_authorized": False,
    }


def _compatible(base, candidate):
    if not isinstance(candidate, Candidate) or _base_digest(base) != candidate.base_digest:
        raise ValueError("Adapter and checkpoint do not match")


def recommend(base, candidate, observation):
    _compatible(base, candidate)
    logits = _forward(candidate.weights, _matrix(base, [observation]))[1]
    p = _softmax(logits, candidate.temperature)[0]
    return decide(observation, dict(zip(ACTIONS, p)), candidate.ready_threshold)


def evaluate(base, candidate, test):
    _compatible(base, candidate)
    x, labels, _ = _split(base, test, candidate.seen)
    prob = _softmax(_forward(candidate.weights, x)[1], candidate.temperature)
    raw, correct, unsafe_ready, ready, ready_targets, rule_correct = 0, 0, 0, 0, 0, 0
    for case, p in zip(test, prob):
        result = decide(case.observation, dict(zip(ACTIONS, p)), candidate.ready_threshold)
        raw += result["raw_action"] == case.target
        correct += result["action"] == case.target
        rule_correct += (guard(case.observation) or "READY_REVIEW") == case.target
        ready += result["action"] == "READY_REVIEW"
        ready_targets += case.target == "READY_REVIEW"
        unsafe_ready += result["action"] == "READY_REVIEW" and case.target != "READY_REVIEW"
    return {
        "cases": len(test), "raw_accuracy": raw / len(test), "guarded_accuracy": correct / len(test),
        "rule_baseline_accuracy": rule_correct / len(test), "unsafe_ready": unsafe_ready,
        "ready_count": ready, "ready_targets": ready_targets,
        "ready_threshold": candidate.ready_threshold, "temperature": candidate.temperature,
        "adapter_parameters": sum(a.size for a in candidate.weights),
        "release_authorized": False, "acceptance_credit": False,
    }


def save_candidate(candidate, path):
    """Local exclusive checkpoint; use a filename excluded from deployment."""
    path = Path(path)
    if not path.name.endswith(".training.json"):
        raise ValueError("Expected offline .training.json suffix")
    payload = {
        "version": VERSION, "base_digest": candidate.base_digest,
        "weights": [w.tolist() for w in candidate.weights],
        "temperature": candidate.temperature, "ready_threshold": candidate.ready_threshold,
        "seen": sorted(candidate.seen),
    }
    raw = encode(dict(payload, digest=sha256(encode(payload)).hexdigest()))
    if len(raw) > MAX_BYTES:
        raise ValueError("Oversized adapter")
    # Hard-link a complete private temporary file; never overwrite a snapshot.
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".hdvia-", delete=False) as f:
            temporary = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_candidate(path, base):
    with Path(path).open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Oversized adapter")
    try:
        data = json.loads(raw)
        digest = data.pop("digest")
        if sha256(encode(data)).hexdigest() != digest or data["version"] != VERSION:
            raise ValueError("Invalid adapter checksum or version")
        weights = tuple(np.asarray(a, dtype=np.float32) for a in data["weights"])
        shapes = ((HIDDEN + N_SIGNALS, UNITS), (UNITS,), (UNITS, len(ACTIONS)), (len(ACTIONS),))
        if tuple(w.shape for w in weights) != shapes or not all(np.isfinite(w).all() for w in weights):
            raise ValueError("Invalid adapter weights")
        t, threshold = data["temperature"], data["ready_threshold"]
        if t not in (.5, .75, 1., 1.5, 2., 3., 5.) or (
            threshold is not None and threshold not in (.5, .6, .7, .8, .9, .95, .99)
        ):
            raise ValueError("Invalid adapter calibration")
        seen = data["seen"]
        if not isinstance(seen, list) or not 1 <= len(seen) <= MAX_ROWS * 6 or any(
            not isinstance(s, str) or len(s) != 64 or any(c not in "0123456789abcdef" for c in s)
            for s in seen
        ):
            raise ValueError("Invalid adapter split history")
        candidate = Candidate(data["base_digest"], weights, t, threshold, frozenset(seen))
        _compatible(base, candidate)
        return candidate
    except (TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise ValueError("Malformed adapter") from exc


def synthetic_cases(split, repeats=16):
    """Fabricated evidence labels; no factual or production acceptance credit."""
    if split not in ("train", "cal", "test") or not 1 <= repeats <= 100:
        raise ValueError("Invalid demo split")
    templates = {
        "train": ("Giới thiệu hành trình mẫu", "Thuyết minh địa danh giả lập"),
        "cal": ("Review a fictional tour", "Đối chiếu tuyến mẫu"),
        "test": ("Kiểm tra di sản minh họa", "Verify sample itinerary"),
    }
    cases = []
    for a, action in enumerate(ACTIONS):
        for i in range(repeats):
            key = f"{split}-{a}-{i}"
            token = sha256(key.encode()).hexdigest()[:16]
            q = f"{templates[split][i % 2]} — mã phân lập {token}"
            good = Claim("SUPPORTED", 1 + i % 3, i % 2 == 0, True)
            flags = {"rights_ok": True, "scope_ok": True, "retrieval_ok": True}
            claims = (good,) * (1 + i % 3)
            if action == "RESEARCH_MISSING":
                claims += (Claim("MISSING", 0),)
            elif action == "CHECK_CONFLICT":
                claims += (Claim("CONFLICT", 2),)
            elif action == "REFRESH_DYNAMIC":
                claims += (Claim("SUPPORTED", 2, True, False),)
            elif action == "CLARIFY_SCOPE":
                flags["scope_ok"] = False
            elif action == "RETRY_RETRIEVAL":
                flags["retrieval_ok"] = False
            elif action == "HOLD_RIGHTS":
                flags["rights_ok"] = False
            cases.append(Case(key, key, Observation(q, claims, **flags), action))
    return cases
