"""Offline checkpoint selection and paired retention checks for a frozen router.

The validation curve selects an adapter before the holdout is read. The final
check can only block or recommend that single adapter for further research.
"""

from math import isfinite


def select_step(curve):
    """Require strict end-to-end gain and zero lost correct labels on validation."""
    if not curve:
        raise ValueError("Missing baseline")
    baseline = curve[0]
    chosen = 0
    for i, point in enumerate(curve):
        n, hits, gained, lost, hidden = (
            point[k] for k in ("n", "hits", "fixed", "lost", "label_lost")
        )
        loss = point["loss"]
        if (
            any(type(x) is not int or x < 0 for x in (n, hits, gained, lost, hidden))
            or not n
            or n != baseline["n"]
            or hits > n
            or gained > n - baseline["hits"]
            or lost > baseline["hits"]
            or not lost <= hidden <= n
            or hits != baseline["hits"] + gained - lost
            or type(loss) not in (int, float)
            or not isfinite(loss)
            or loss < 0
            or (i == 0 and (lost or gained or hidden))
        ):
            raise ValueError("Invalid validation counts or loss")
        if hidden or hits <= baseline["hits"]:
            continue
        previous = curve[chosen]
        if (hits, -loss) > (previous["hits"], -previous["loss"]):
            chosen = i
    return chosen


def retention_report(expected, pairs, labels):
    """Compare every sealed (id, split, head, label) against the same parent.

    All samples require both a correct head and its correct label. Previously
    correct within-head predictions are protected even behind a wrong gate.
    """
    plan = {}
    for item in expected:
        key, split, head, truth = (item[k] for k in ("id", "split", "head", "label"))
        if (
            not isinstance(key, str)
            or not key.strip()
            or key in plan
            or split not in ("holdout", "replay")
            or head not in labels
            or truth not in labels[head]
        ):
            raise ValueError("Invalid evaluation plan")
        plan[key] = split, head, truth

    def counts():
        return {
            "n": 0,
            "parent": 0,
            "candidate": 0,
            "fixed": 0,
            "lost": 0,
            "label_lost": 0,
        }

    stats = {
        split: {"total": counts(), "heads": {h: counts() for h in labels}}
        for split in ("holdout", "replay")
    }
    for pair in pairs:
        item = plan.pop(pair["id"], None)
        if item is None:
            raise ValueError("Duplicate or unknown result")
        split, head, truth = item
        gate = pair["gate"]
        before, after = pair["parent"], pair["candidate"]
        if (
            gate not in labels
            or (gate == "vision") != (head == "vision")
            or pair["candidate_gate"] != gate
            or before not in labels[head]
            or after not in labels[head]
        ):
            raise ValueError("Invalid prediction or altered router")
        old = gate == head and before == truth
        new = gate == head and after == truth
        for scope in (stats[split]["total"], stats[split]["heads"][head]):
            scope["n"] += 1
            scope["parent"] += old
            scope["candidate"] += new
            scope["fixed"] += new and not old
            scope["lost"] += old and not new
            scope["label_lost"] += before == truth and after != truth

    if (
        plan
        or not labels
        or any(
            not item["n"]
            for group in stats.values()
            for item in group["heads"].values()
        )
    ):
        raise ValueError("Incomplete evaluation")
    keep = stats["holdout"]["total"]["fixed"] > 0 and all(
        group["total"]["label_lost"] == 0 for group in stats.values()
    )
    return {
        "scores": stats,
        "decision": "RESEARCH_CANDIDATE" if keep else "RETAIN_PARENT",
        "release_authorized": False,
        "training_credit": False,
    }
