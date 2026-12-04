from real_world_readiness import build_route_matrix_summary, evaluate_readiness

def test_readiness_blocks_when_core_gates_are_missing():
    report = evaluate_readiness({})
    assert report.release_stage == "HARDENING"
    assert not report.ready_for_public_beta
    assert "system_stability" in report.blockers
    assert "recovery" in report.blockers

def test_readiness_reaches_official_only_with_explicit_launch_approval():
    metrics = {
        "system_stability": 0.995,
        "intelligence_evidence": 0.95,
        "real_world_routes": 0.97,
        "pilot_users": 0.95,
        "monitoring": 1.0,
        "recovery": 1.0,
        "pilot_complete": True,
        "public_beta_complete": True,
        "official_launch_approved": True,
    }
    report = evaluate_readiness(metrics)
    assert report.release_stage == "OFFICIAL"
    assert report.ready_for_official

def test_route_matrix_summary_never_hides_failures():
    summary = build_route_matrix_summary([
        {"route_id": "dn-hoi-an", "status": "PASS"},
        {"route_id": "dn-hue", "status": "FAIL"},
        {"route_id": "hn-nb", "status": "PASS"},
    ])
    assert summary["total_routes"] == 3
    assert summary["passed_routes"] == 2
    assert summary["failed_routes"] == 1
    assert summary["pass_rate"] == round(2 / 3, 4)
    assert summary["blocking_routes"] == ["dn-hue"]
