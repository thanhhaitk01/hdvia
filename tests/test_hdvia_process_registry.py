"""Structural ownership is not runtime acceptance."""
from pathlib import Path
from unittest.mock import patch
import pytest
import hdvia_process_registry as registry
import hdvia_automation_coordinator as coordinator
import hdvia_evolution_control as evolution
import vercel_process_routing as routing

ROOT = Path(__file__).resolve().parents[1]

def test_existing_control_planes_share_canonical_registry():
    assert coordinator.CAPABILITIES is registry.CAPABILITIES
    assert evolution.EXTENSIONS is registry.EXTENSIONS
    assert evolution.PROCESS_IDS is routing.PROCESS_IDS is registry.PROCESS_IDS
    assert evolution.ABILITY_GROUPS is registry.ABILITY_GROUPS
    assert routing.ROUTES is registry.ROUTES
    report = registry.validate_registry(ROOT)
    assert report == {"brain_capabilities": 8, "processes": 28,
                      "handoff_contracts": 11, "runtime_verified": False,
                      "release_authorized": False}

def test_same_ownership_in_all_existing_reports():
    rows = routing.routing_report({}, {"state": "NO_TICK_RECEIPT", "latest": None})["processes"]
    review = evolution.capability_review("a"*40)["processes"]
    inventory = coordinator.inventory(ROOT)
    for row in rows + review + inventory:
        for key, value in registry.owner_for(row["id"]).items():
            assert row[key] == value
        assert row["acceptance"] == "NOT_VERIFIED"
    assert len(rows) == len(review) == 28
    assert len(inventory) == 28
    assert [r["id"] for r in inventory]==list(registry.PROCESS_IDS)
    routed={r["id"]:r for r in rows}
    for row in inventory:
        assert not row["missing_files"]
        assert all(row[k]==routed[row["id"]][k] for k in ("route","trigger","scope"))
    assert inventory[-2]["route"]==inventory[-1]["route"]=="PLAN_ONLY"

def test_missing_and_unknown_ownership_fail_closed():
    incomplete = dict(registry.PROCESS_OWNER)
    del incomplete["28"]
    with patch.object(registry, "PROCESS_OWNER", incomplete):
        with pytest.raises(ValueError, match="Process inventory mismatch"):
            registry.validate_registry(ROOT)
    with patch.object(registry, "PROCESS_OWNER", {**registry.PROCESS_OWNER, "28": "missing"}):
        with pytest.raises(ValueError, match="Unassigned process owner"):
            registry.validate_registry(ROOT)

def test_missing_owner_file_is_not_accepted(tmp_path):
    with pytest.raises(ValueError, match="Missing owner or implementation"):
        registry.validate_registry(tmp_path)


def test_incomplete_ability_groups_and_empty_route_rejected():
    groups=dict(registry.ABILITY_GROUPS)
    groups["extra"]=("28",)
    with patch.object(registry,"ABILITY_GROUPS",groups):
        with pytest.raises(ValueError,match="Legacy ability coverage mismatch"):
            registry.validate_registry(ROOT)
    routes={**registry.ROUTES,"28":("PLAN_ONLY","","recovery")}
    with patch.object(registry,"ROUTES",routes):
        with pytest.raises(ValueError,match="Invalid process route"):
            registry.validate_registry(ROOT)


def test_unknown_route_and_planning_boundary_rejected():
    for pid, route, error in (
        ("01",("UNRECOGNIZED_ROUTE","REVIEW","fixture"),"Invalid process route"),
        ("28",("VERCEL_REQUEST","USER_REQUEST","fixture"),"Planning-only boundary mismatch"),
        ("01",("PLAN_ONLY","REVIEW","fixture"),"Planning-only boundary mismatch"),
    ):
        with patch.object(registry,"ROUTES",{**registry.ROUTES,pid:route}):
            with pytest.raises(ValueError,match=error):
                registry.validate_registry(ROOT)
