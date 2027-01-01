import pytest
from hdvia_neural.retention import retention_report, select_step


def point(hits=3, fixed=0, lost=0, label_lost=0, loss=1.0):
    return {
        "n": 6,
        "hits": hits,
        "fixed": fixed,
        "lost": lost,
        "label_lost": label_lost,
        "loss": loss,
    }


def test_selection_protects_each_hit_and_uses_earliest_tie():
    curves = [point(), point(5, 3, 1, 1), point(4, 1, label_lost=1)]
    assert select_step(curves) == 0
    curves.extend([point(4, 1), point(4, 1, loss=0.5), point(4, 1, loss=0.5)])
    assert select_step(curves) == 4


@pytest.mark.parametrize(
    "bad",
    [
        point(loss=float("nan")),
        point(loss=float("inf")),
        point(2),
        point(7, 4),
        point(3, 1, 1),
        point(fixed=False),
        dict(point(), n=7),
    ],
)
def test_invalid_curve(bad):
    with pytest.raises(ValueError):
        select_step([point(), bad])


LABELS = {"routing": ["ROUTE", "WEATHER"], "language": ["SITE", "COACH"]}
PLAN = [
    {"id": f"{s}-{h}", "split": s, "head": h, "label": values[0]}
    for s in ("holdout", "replay")
    for h, values in LABELS.items()
]


def paired():
    return [
        {
            "id": t["id"],
            "gate": t["head"],
            "candidate_gate": t["head"],
            "parent": "WEATHER" if i == 0 else t["label"],
            "candidate": t["label"],
        }
        for i, t in enumerate(PLAN)
    ]


def test_holdout_gain_without_replay_regression_is_research_only():
    result = retention_report(PLAN, paired(), LABELS)
    assert result["decision"] == "RESEARCH_CANDIDATE"
    assert result["release_authorized"] is result["training_credit"] is False
    assert result["scores"]["holdout"]["total"]["fixed"] == 1
    cases = paired()
    cases[0]["candidate"] = "WEATHER"
    assert retention_report(PLAN, cases, LABELS)["decision"] == "RETAIN_PARENT"


@pytest.mark.parametrize("gate", ["language", "routing"])
def test_replay_loss_blocks_even_when_wording_gain_masks_it(gate):
    cases = paired()
    cases[-1].update(gate=gate, candidate_gate=gate, candidate="COACH")
    result = retention_report(PLAN, cases, LABELS)
    assert result["decision"] == "RETAIN_PARENT"
    assert result["scores"]["replay"]["total"]["label_lost"] == 1


def test_router_drift_missing_and_duplicate_samples_stop_the_review():
    cases = paired()
    for invalid in (
        cases[:-1],
        cases + cases[:1],
        [dict(cases[0], candidate_gate="language"), *cases[1:]],
    ):
        with pytest.raises(ValueError):
            retention_report(PLAN, invalid, LABELS)
    with pytest.raises(ValueError):
        retention_report(PLAN[:-1], cases[:-1], LABELS)
