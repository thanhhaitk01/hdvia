from development_brain import DevelopmentBrain


def test_development_brain_identifies_weakest_capabilities():
    brain = DevelopmentBrain()
    assessment = brain.assess([
        {"area": "REASONING", "score": 0.9},
        {"area": "LEARNING", "score": 0.8},
        {"area": "COMMUNICATION", "score": 0.3},
        {"area": "MEDIA_TRUTH", "score": 0.4},
    ])
    assert assessment["weakest_areas"][0] == "COMMUNICATION"
    assert assessment["overall"] >= 0


def test_development_brain_creates_governed_improvement_cycle():
    brain = DevelopmentBrain()
    plan = brain.plan({"weakest_areas": ["REASONING", "MEDIA_TRUTH", "LEARNING"]})
    assert plan["cycle"] == "ASSESS → GAP → GOAL → PRACTICE → EVALUATE → IMPROVE"
    assert len(plan["goals"]) == 3
    assert plan["model_retraining"] is False


def test_development_brain_health_does_not_infer_readiness():
    brain = DevelopmentBrain()
    health = brain.health()
    assert health["status"] == "NOT_OBSERVED"
    assert health["continuous"] is True
    assert health["runtime_verified"] is False
    report = brain.assess([{"area":"REASONING","score":float("nan")},
                          {"area":"REASONING","score":True},
                          {"area":"REASONING","score":1.5},
                          {"area":"LEARNING","score":0.5}])
    assert report["areas"]["REASONING"] is None
    assert report["areas"]["LEARNING"] == 0.5
    assert "REASONING" in report["unobserved_areas"]
    assert not report["all_areas_observed"]
