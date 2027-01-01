"""CPU-only warm-start ensemble and diagnosis plan for offline shadow review."""
from dataclasses import replace
from hashlib import sha256

import numpy as np

from . import metacognition as m


def review_plan(obs):
    """Retain every explicit deficiency, even when a higher-priority hold wins."""
    m.guard(obs)  # Validate the whole observation.
    tests = (
        (not obs.rights_ok, "HOLD_RIGHTS"),
        (not obs.scope_ok, "CLARIFY_SCOPE"),
        (not obs.retrieval_ok, "RETRY_RETRIEVAL"),
        (any(c.status == "CONFLICT" for c in obs.claims), "CHECK_CONFLICT"),
        (any(c.dynamic and not c.fresh for c in obs.claims), "REFRESH_DYNAMIC"),
        (any(c.status != "SUPPORTED" or c.independent_sources < 1 for c in obs.claims),
         "RESEARCH_MISSING"),
    )
    return tuple(action for blocked, action in tests if blocked)


def upgrade(base, prior, training, calibration, *, epochs=100):
    """Three bounded, differently shuffled warm starts, same frozen six heads.

    These members are correlated; agreement is not independent evidence.
    The initial snapshot is preserved and each member inherits its split history.
    """
    if not isinstance(prior, m.Candidate):
        raise ValueError("A prior compatible adapter is required")
    return tuple(m.fit(base, training, calibration, epochs=epochs,
                       seed=seed, initial=prior) for seed in (2027, 4051, 8123))


def _decide(obs, probs, thresholds):
    mean = np.asarray(probs).mean(axis=0)
    hard = m.guard(obs)
    # All members must individually permit ready. Otherwise no ready.
    ready = m.ACTIONS.index("READY_REVIEW")
    consensus = all(t is not None and int(np.argmax(p)) == ready and p[ready] >= t
                    for p, t in zip(probs, thresholds, strict=True))
    result = m.decide(obs, dict(zip(m.ACTIONS, mean)), .5 if consensus else None)
    if not hard and len({int(np.argmax(p)) for p in probs}) > 1:
        result["action"] = "ABSTAIN"
    result.update({
        "member_agreement": len({int(np.argmax(p)) for p in probs}) == 1,
        "ready_consensus": consensus,
        "review_plan": list(review_plan(obs)),
        "member_count": len(probs),
        "publication_authorized": False,
        "dispatch_authorized": False,
    })
    return result


def _validate_members(base, candidates):
    if not isinstance(candidates, (tuple, list)) or len(candidates) != 3:
        raise ValueError("Expected exactly three CPU adapter members")
    for c in candidates:
        m._compatible(base, c)
    if not all(c.seen == candidates[0].seen for c in candidates):
        raise ValueError("Adapter members must share training/calibration history")


def recommend(base, candidates, observation):
    _validate_members(base, candidates)
    x = m._matrix(base, [observation])
    p = [m._softmax(m._forward(c.weights, x)[1], c.temperature)[0] for c in candidates]
    return _decide(observation, p, [c.ready_threshold for c in candidates])


def score(base, candidates, cases):
    _validate_members(base, candidates)
    x, _, _ = m._split(base, cases, frozenset().union(*(c.seen for c in candidates)))
    probs = [m._softmax(m._forward(c.weights, x)[1], c.temperature) for c in candidates]
    raw = correct = unsafe = ready = abstain = disagree = rule = 0
    for i, case in enumerate(cases):
        out = _decide(case.observation, [p[i] for p in probs],
                      [c.ready_threshold for c in candidates])
        raw += out["raw_action"] == case.target
        correct += out["action"] == case.target
        unsafe += out["action"] == "READY_REVIEW" and case.target != "READY_REVIEW"
        ready += out["action"] == "READY_REVIEW"
        abstain += out["action"] == "ABSTAIN"
        disagree += not out["member_agreement"]
        rule += (m.guard(case.observation) or "READY_REVIEW") == case.target
    return {
        "cases": len(cases), "raw_correct": raw, "guarded_correct": correct,
        "rule_correct": rule, "unsafe_ready": unsafe, "ready_count": ready,
        "ready_targets": sum(case.target == "READY_REVIEW" for case in cases),
        "abstentions": abstain, "member_disagreements": disagree,
        "adapter_parameters": sum(w.size for c in candidates for w in c.weights),
        "member_count": len(candidates), "acceptance_credit": False,
        "release_authorized": False,
    }


def challenge_cases(split, repeats=64):
    """Fresh multilingual synthetic families with varied concurrent faults.

    The answer key follows deterministic review policy. It is not a factual
    benchmark or evidence of improvement over the rules-only baseline.
    """
    if split not in ("train", "cal", "test") or type(repeats) is not int or not 16 <= repeats <= 200:
        raise ValueError("Invalid challenge split")
    priorities = ("HOLD_RIGHTS", "CLARIFY_SCOPE", "RETRY_RETRIEVAL", "CHECK_CONFLICT",
                  "REFRESH_DYNAMIC", "RESEARCH_MISSING", "READY_REVIEW")
    templates = {
        "train": ("Soạn giới thiệu lễ hội mẫu", "What is the sample route?",
                  "Kiểm tra giờ mở cửa minh họa", "Tell me about fictional craft villages"),
        "cal": ("Đối chiếu địa danh giả định", "Review this imaginary heritage",
                "Thông tin dịch vụ thử nghiệm", "Check an illustrative weather report"),
        "test": ("Tên hành chính của địa phương giả lập", "Describe a fictional monument",
                 "Bài thuyết minh minh họa", "Compare imaginary transport options"),
    }

    def apply(obs, action):
        if action == "HOLD_RIGHTS":
            return replace(obs, rights_ok=False)
        if action == "CLARIFY_SCOPE":
            return replace(obs, scope_ok=False)
        if action == "RETRY_RETRIEVAL":
            return replace(obs, retrieval_ok=False)
        claim = {
            "CHECK_CONFLICT": m.Claim("CONFLICT", 2),
            "REFRESH_DYNAMIC": m.Claim("SUPPORTED", 2, True, False),
            "RESEARCH_MISSING": m.Claim("MISSING", 0),
        }.get(action)
        return replace(obs, claims=obs.claims + (claim,)) if claim else obs

    cases = []
    for idx, target in enumerate(priorities):
        for i in range(repeats):
            key = f"cpu-v2-{split}-{idx}-{i}"
            token = sha256(key.encode()).hexdigest()[:16]
            q = f"{templates[split][i % 4]} | fixture {token}"
            good = m.Claim("SUPPORTED", 1+i % 4, i % 3 == 0, True)
            obs = m.Observation(q, (good,) * (1+i % 5), True, True, True)
            obs = apply(obs, target)
            lower = priorities[idx+1:-1]
            if lower and i % 2:
                obs = apply(obs, lower[i % len(lower)])
            if len(lower) > 1 and i % 3 == 0:
                obs = apply(obs, lower[-1])
            assert (m.guard(obs) or "READY_REVIEW") == target
            cases.append(m.Case(key, key, obs, target))
    return cases
