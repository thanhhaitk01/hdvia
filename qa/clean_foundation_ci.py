"""Exact 1.0 branch offline application acceptance lane.

Runs existing application/policy regression tests without source network
access. No live worker, source grant, database migration or release approval.
The isolated PostgreSQL integration tests run separately in the existing CI.
"""
import os
import json
import re
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TESTS=(
    "tests/test_app_contract.py",
    "tests/test_vietnamese_ui_urls.py",
    "tests/test_auth_registration_flow_2_4_1.py",
    "tests/test_approved_shell_contract.py",
    "tests/test_adaptive_content.py",
    "tests/test_persistent_db.py",
    "tests/test_production_storage_preflight.py",
    "qa_candidate_tests/test_evolution_safety.py",
    "qa_candidate_tests/test_snapshot_retest.py",
    "tests/test_auto_verification_policy.py",
    "tests/test_identity_authorization_db_integration.py",
    "tests/test_identity_authorization_hardening_2_4_1.py",
    "tests/test_championship_rules.py",
    "qa_candidate_tests/test_issue64_runtime.py",
    "tests/test_weather_shared.py",
    "tests/test_weather_routing_boundary.py",
    "tests/test_learning_queue_scope_identity.py",
    "tests/test_learning_verified_scope.py",
    "tests/test_quick_incident_policy.py",
    "tests/test_language_interaction_engine.py",
    "tests/test_guide_scenario_review.py",
    "tests/test_guide_curriculum.py",
    "tests/test_guide_claim_trace.py",
    "tests/test_phase2_narration.py",
    "qa_candidate_tests/test_specialist_intelligence_holdout.py",
    "qa_candidate_tests/test_food_registry_identity.py",
    "tests/test_phase2_operations_followup.py",
    "tests/test_phase2_journey_evidence_flow.py",
    "qa_candidate_tests/test_phase2_media_publication.py",
    "qa_candidate_tests/test_phase2_security_handoff_holdout.py",
    "tests/test_chat_context.py",
    "tests/test_journey_data_fusion_1148.py",
    "tests/test_open_api_orchestrator_1145.py",
    "tests/test_answer_scope_regression.py",
    "tests/test_tour_route_geometry.py",
    "tests/test_tour_briefing.py",
    "tests/test_guide_followup.py",
    "tests/test_workspace_a.py",
    "tests/test_spatial_route_review.py",
    "tests/test_reviewed_route_context.py",
    "tests/test_phase2_tour_activity_budget.py",
    "qa_candidate_tests/test_phase2_image_subject_contract.py",
    "tests/test_public_api_response_sanitization.py",
    "qa_candidate_tests/test_integrated_specialist_focus.py",
    "tests/test_adaptive_policy.py",
    "tests/test_administrative_crosswalk_review.py",
    "tests/test_administrative_parent_integrity.py",
    "tests/test_knowledge_effective_publication.py",
    "tests/test_specialist_journey_focus.py",
    "tests/test_supplied_weather_plan.py",
    "tests/test_journey_form_retention.py",
    "tests/test_1_0_consolidation_boundaries.py",
    "tests/test_answer_language_audit.py",
    "tests/test_100k_tourism_questions.py::test_answer_contract_matrix_across_vietnam_tourism_domains",
)

# Representative component checks, not complete process acceptance.
PROCESS_CASES = {
    "01": ("test_foundation_handoff", "test_actual_evaluation_handoff_is_held_and_does_not_store_raw_query"),
    "02": ("test_foundation_handoff", "test_clean_checkout_research_plan_without_archived_receipts"),
    "03": ("test_knowledge_ledger_postgres", "test_shared_research_to_cognition_and_followup_recovery"),
    "04": ("test_brain_connection_contracts", "test_cns_keeps_distinct_resolver_identity_across_specialists"),
    "05": ("test_integrated_intelligence", "test_rights_metadata_does_not_verify_pixels_or_other_questions"),
    "06": ("test_hdvia_live_access_freshness", "test_recent_fetch_does_not_validate_expired_claim"),
    "07": ("test_foundation_strengthening", "test_research_feedback_priority_keeps_exact_scope_and_negative_grants"),
    "08": ("test_cognitive_control", "test_transfer_delay_simulation_uses_only_independent_estimated_windows"),
    "09": ("test_weather_routing_boundary", "test_weather_with_degraded_forecast_stays_in_weather_module"),
    "10": ("test_knowledge_ledger_postgres", "test_shared_research_to_cognition_and_followup_recovery"),
    "11": ("test_auto_verification_policy", "test_complete_guide_shadow_only"),
    "12": ("test_auto_verification_policy", "test_shopping_always_requires_administrator"),
    "13": ("test_auto_verification_policy", "test_conflicts_scope_and_time"),
    "14": ("test_identity_authorization_hardening_2_4_1", "test_admin_role_change_requires_matching_verified_business_identity"),
    "15": ("test_championship_rules", "test_structural_qa_requires_source_traceability_and_binds_candidate_version"),
    "16": ("test_championship_rules", "test_attempt_score_is_computed_from_server_answer_key"),
    "17": ("test_championship_rules", "test_private_weekly_rank_uses_completed_same_week_attempts"),
    "18": ("test_hdvia_automation_control", "test_parallel_interrupted_feedback_chain_matches_serial_checkpoint_results"),
    "19": ("test_foundation_strengthening", "test_feedback_failure_reaches_recovery_owner_without_authorizing_repair"),
    "20": ("test_foundation_runtime_hardening", "test_nested_provider_budget_cannot_extend_parent"),
    "21": ("test_hdvia_automation_control", "test_dependencies_and_priority"),
    "22": ("test_hdvia_automation_control", "test_checkpoint_rejects_valid_feedback_from_another_cell"),
    "23": ("test_foundation_runtime_hardening", "test_nested_provider_budget_cannot_extend_parent"),
    "24": ("test_hdvia_checkpoint_recovery", "test_backup_restore_and_continue"),
    "25": ("test_hdvia_evolution_control", "test_evolution_plan_rejects_hidden_case_regression_despite_higher_total"),
    "26": ("test_hdvia_automation_control", "test_security_hold_blocks_new_and_inflight_tasks_after_restart"),
    "27": ("test_hdvia_evolution_control", "test_traceable_answer_review_binds_revision_without_accepting_quality"),
    "28": ("test_knowledge_ledger_postgres", "test_shared_research_to_cognition_and_followup_recovery"),
}
TECHNOLOGY_CASES = {
    "01": ("test_cognitive_control", "test_hybrid_review_keeps_operational_dependencies_and_all_tasks"),
    "02": ("test_cognitive_control", "test_reviewed_two_hop_retrieval_never_promotes_indirect_relation"),
    "03": ("test_brain_connection_contracts", "test_cns_keeps_distinct_resolver_identity_across_specialists"),
    "04": ("test_language_interaction_engine", "test_normal_request_uses_local_language_profile_without_preview"),
    "05": ("test_cognitive_control", "test_guide_delivery_contract_checks_mode_duration_and_rendered_facets"),
    "06": ("test_cognitive_control", "test_transfer_delay_simulation_uses_only_independent_estimated_windows"),
    "07": ("test_foundation_strengthening", "test_spoken_narrative_connects_to_offline_speech_preparation"),
    "08": ("test_cognitive_control", "test_reported_conflict_takes_priority_without_typed_matrix"),
    "09": ("test_hdvia_automation_control", "test_parallel_interrupted_feedback_chain_matches_serial_checkpoint_results"),
    "10": ("test_hdvia_evolution_control", "test_evolution_plan_rejects_hidden_case_regression_despite_higher_total"),
}

# Representative handoff checks: several boundaries share an actual
# disposable-ledger lifecycle, not eleven independent runtime receipts.
_SHARED_LIFECYCLE=("test_knowledge_ledger_postgres","test_shared_research_to_cognition_and_followup_recovery")
HANDOFF_CASES={
    ("recognition","reasoning"):("test_brain_connection_contracts","test_cns_keeps_distinct_resolver_identity_across_specialists"),
    ("reasoning","research"):("test_foundation_handoff","test_empty_shared_topic_keeps_exact_scope_for_held_research"),
    ("research","verification"):_SHARED_LIFECYCLE,
    ("verification","knowledge"):_SHARED_LIFECYCLE,
    ("knowledge","synthesis"):_SHARED_LIFECYCLE,
    ("reasoning","synthesis"):_SHARED_LIFECYCLE,
    ("synthesis","evaluation"):_SHARED_LIFECYCLE,
    ("evaluation","research"):("test_knowledge_ledger_postgres","test_shared_answer_feedback_retained_and_replayed"),
    ("research","memory"):_SHARED_LIFECYCLE,
    ("memory","research"):_SHARED_LIFECYCLE,
    ("evaluation","evolution"):_SHARED_LIFECYCLE,
}


def component_observations(paths):
    """Read named pytest JUnit cases from the current isolated CI run."""
    import xml.etree.ElementTree as ET
    from hdvia_process_registry import PROCESS_IDS, technology_inventory, BRAIN_HANDOFFS, ABILITY_GROUPS
    if (set(PROCESS_CASES)!=set(PROCESS_IDS) or set(TECHNOLOGY_CASES)!={g["id"] for g in technology_inventory()}
            or set(HANDOFF_CASES)!={(a,b) for a,b,_ in BRAIN_HANDOFFS}):
        raise ValueError("Component observation inventory mismatch")
    results={}
    for path in paths:
        path=Path(path)
        if not path.is_file():
            continue
        if path.stat().st_size>8_000_000:
            raise ValueError("Oversized CI test receipt")
        for case in ET.parse(path).iter("testcase"):
            name=case.get("name","").split("[",1)[0]
            modules=[m for m in case.get("classname","").split(".") if m.startswith("test_")]
            if len(modules)!=1 or not name:
                continue
            state=("FAILED" if case.find("failure") is not None or case.find("error") is not None
                   else "SKIPPED" if case.find("skipped") is not None else "PASSED")
            results.setdefault((modules[0],name),[]).append(state)
    def rows(mapping):
        out=[]
        for ident,case in mapping.items():
            states=results.get(case,[])
            state=("NOT_MAPPED" if case is None else "NOT_OBSERVED" if not states
                   else "COMPONENT_CHECK_FAILED" if "FAILED" in states
                   else "COMPONENT_CHECK_INCOMPLETE" if "SKIPPED" in states
                   else "COMPONENT_CHECK_PASSED")
            out.append({"id":ident,"representative_case":list(case) if case else None,
                        "observed_cases":len(states),"state":state,"acceptance":"NOT_VERIFIED"})
        return out
    processes=rows(PROCESS_CASES)
    by_process={row["id"]:row["state"] for row in processes}
    handoffs=[{**{k:v for k,v in row.items() if k!="id"},
               "from":row["id"][0],"to":row["id"][1]}
              for row in rows(HANDOFF_CASES)]
    groups=[]
    for name,ids in ABILITY_GROUPS.items():
        states={pid:by_process[pid] for pid in ids}
        groups.append({"name":name,"process_states":states,
                       "representative_process_checks_passed":sum(
                           state=="COMPONENT_CHECK_PASSED" for state in states.values()),
                       "process_count":len(ids),"acceptance":"NOT_VERIFIED"})
    return {"scope":"REPRESENTATIVE_OFFLINE_COMPONENT_CHECKS_ONLY",
            "processes":processes,"technology_groups":rows(TECHNOLOGY_CASES),
            "handoffs":handoffs,"ability_groups":groups,
            "shared_handoff_checks_not_independent":True,
            "runtime_verified":False,"release_authorized":False}


def execution_observations(paths, sha):
    """Index version-bound traces emitted by passing integration tests."""
    import hashlib
    import xml.etree.ElementTree as ET
    from hdvia_process_registry import BRAIN_HANDOFFS, PROCESS_IDS
    from qa.unified_learning_handoff import _digest

    if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("Exact execution trace revision required")
    processes = {pid: [] for pid in PROCESS_IDS}
    handoffs = {(a, b): [] for a, b, _ in BRAIN_HANDOFFS}
    traces = []
    seen = set()
    for path in map(Path, paths):
        if not path.is_file():
            continue
        if path.stat().st_size > 8_000_000:
            raise ValueError("Oversized execution trace report")
        raw = path.read_bytes()
        report_digest = hashlib.sha256(raw).hexdigest()
        for case in ET.fromstring(raw).iter("testcase"):
            if any(case.find(state) is not None for state in ("failure", "error", "skipped")):
                continue
            for prop in case.findall("./properties/property[@name='hdvia.execution.v1']"):
                value = prop.get("value", "")
                if len(value) > 16000:
                    raise ValueError("Oversized execution observation")
                row = json.loads(value)
                if not isinstance(row, dict) or set(row) != {
                    "target_sha", "process_ids", "handoff", "observed", "trace_sha256"
                }:
                    raise ValueError("Invalid execution observation")
                fingerprint = row.pop("trace_sha256")
                ids = row["process_ids"]
                edge = row["handoff"]
                if (row["target_sha"] != sha or fingerprint != _digest(row) or fingerprint in seen
                        or not isinstance(ids, list) or any(not isinstance(pid, str) or pid not in processes for pid in ids)
                        or len(ids) != len(set(ids)) or not isinstance(row["observed"], dict) or not row["observed"]
                        or (edge is not None and (not isinstance(edge, list) or len(edge) != 2
                            or any(not isinstance(end, str) for end in edge) or tuple(edge) not in handoffs))
                        or (not ids and edge is None)):
                    raise ValueError("Unbound, duplicate or invalid execution trace")
                seen.add(fingerprint)
                traces.append({**row, "trace_sha256": fingerprint, "junit_sha256": report_digest,
                               "test": f'{case.get("classname")}::{case.get("name")}'})
                for pid in ids:
                    processes[pid].append(fingerprint)
                if edge is not None:
                    handoffs[tuple(edge)].append(fingerprint)

    def entry(ids):
        return {"state": "ISOLATED_TRACE_OBSERVED" if ids else "NO_INTEGRATION_TRACE",
                "trace_ids": ids, "acceptance": "NOT_VERIFIED"}

    return {"target_sha": sha, "scope": "ISOLATED_EXECUTION_ONLY", "traces": traces,
            "processes": [{"id": pid, **entry(ids)} for pid, ids in processes.items()],
            "handoffs": [{"from": a, "to": b, **entry(ids)} for (a, b), ids in handoffs.items()],
            "independent_operator_verified": False, "runtime_verified": False}

def require_scope(env,sha):
    event, ref = env.get("GITHUB_EVENT_NAME"), env.get("GITHUB_REF")
    valid_event = (event == "push" and ref in (
        "refs/heads/1.0", "refs/heads/codex/hdvia-1-0-operational-readiness")) or (
        event == "workflow_dispatch" and ref in (
            "refs/heads/1.0", "refs/heads/qa/issue-59-release-gate")
        and env.get("HDVIA_QA_EXPECTED_SHA") == sha)
    if (not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha)
            or env.get("GITHUB_SHA")!=sha
            or not valid_event
            or env.get("HDVIA_QA_REPOSITORY_STOP") != "1"
            or env.get("GITHUB_ACTIONS")!="true"
            or env.get("GITHUB_REPOSITORY")!="thanhhaitk01/hdvia"
            or env.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND")!="file"
            or env.get("HDVIA_TASK_CHECKPOINT_BACKEND")!="file"
            or env.get("VERCEL_ENV") not in (None,"","qa")
            or any(env.get(k) for k in (
                "VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL",
                "NEON_POSTGRES_URL","NEON_DATABASE_URL_UNPOOLED",
                "POSTGRES_PRISMA_URL","SUPABASE_DB_URL",
                "HDVIA_PREVIEW_DATABASE_URL","HDVIA_RUNTIME_DATABASE_URL","HDVIA_QA_KNOWLEDGE_DATABASE_URL"))):
        raise RuntimeError("Exact isolated 1.0 CI scope required")

TECHNICAL_STEPS=("checkout_identity","version_contract","research_sync",
                 "offline_performance","application_events","disposable_postgres")
STEP_OUTCOMES={"success","failure","cancelled","skipped"}

def technical_receipt(env,sha,*,baseline_bundle,report,outcomes):
    """Summarize exact-checkout technical evidence; never authorize a phase.

    The caller obtains outcomes from GitHub Actions' step context, not from
    a worker's self-assessment. Inventory is not per-process runtime proof.
    """
    require_scope(env,sha)
    if (not isinstance(outcomes,dict) or set(outcomes)!=set(TECHNICAL_STEPS)
            or any(v not in STEP_OUTCOMES for v in outcomes.values())):
        raise ValueError("Invalid technical step outcomes")
    from hdvia_process_registry import (BRAIN_HANDOFFS, ABILITY_GROUPS, PROCESS_IDS,
                                        owner_for, process_identity_contract, technology_inventory)
    expected={"brain_capabilities":8,"support_departments":5,
              "ability_groups":12,"processes":28,"handoff_contracts":11,"technology_groups":10}
    if (not isinstance(report,dict)
            or report.get("release")!="1.0.0"
            or any(report.get(k)!=v for k,v in expected.items())
            or report.get("installed_versions_checked") is not True
            or report.get("retired_operational_state_absent") is not True
            or report.get("runtime_verified") is not False
            or report.get("release_authorized") is not False):
        raise ValueError("Invalid foundation version report")
    bundle=report.get("bundle_sha256")
    if not isinstance(bundle,str) or not re.fullmatch(r"[0-9a-f]{64}",bundle):
        raise ValueError("Invalid foundation fingerprint")
    unchanged=bundle==baseline_bundle
    passed=unchanged and all(v=="success" for v in outcomes.values())
    return {"mode":"EXACT_1_0_OFFLINE_TECHNICAL_RECEIPT","sha":sha,
            "bundle_sha256":bundle,"bundle_unchanged":unchanged,
            "technical_steps":dict(outcomes),
            "technical_state":"TECHNICAL_CHECKS_PASSED" if passed else "HOLD_TECHNICAL_CHECKS",
            "packaged_operational_knowledge_empty":True,
            "inventory":expected,
            "process_identity":process_identity_contract(),
            "processes":[{"id":pid,**owner_for(pid),"runtime_state":"NOT_OBSERVED"}
                         for pid in PROCESS_IDS],
            "ability_groups":{name:list(ids) for name,ids in ABILITY_GROUPS.items()},
            "handoffs":[{"from":a,"to":b,"contract":contract,"acceptance":"NOT_VERIFIED"}
                        for a,b,contract in BRAIN_HANDOFFS],
            "technology_groups":technology_inventory(),
            "reference_separation":"REVIEW_REQUIRED",
            "data_acquisition_authorized":False,"publication_authorized":False,
            "production_write":False,"deployment_authorized":False,
            "runtime_verified":False,"formal_acceptance":"NOT_VERIFIED",
            "release_authorized":False}

def main():
    sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    require_scope(os.environ,sha)
    import sys
    if sys.argv[1:]==["--receipt"]:
        from qa.foundation_version_contract import inspect
        report=inspect(ROOT,installed=True)
        result=technical_receipt(os.environ,sha,
            baseline_bundle=os.environ.get("HDVIA_QA_BASELINE_BUNDLE"),
            report=report,
            outcomes={name:os.environ.get("HDVIA_QA_"+name.upper(),"skipped")
                      for name in TECHNICAL_STEPS})
        temp=Path(os.environ["RUNNER_TEMP"])
        paths = [temp/name for name in ("hdvia-research.xml","hdvia-performance.xml","hdvia-app.xml","hdvia-postgres.xml")]
        result["component_observations"]=component_observations(paths)
        result["execution_observations"]=execution_observations(paths, sha)
        print("HDVIA_TECHNICAL_RECEIPT "+json.dumps(result,sort_keys=True))
        return 0 if result["technical_state"]=="TECHNICAL_CHECKS_PASSED" else 1
    if sys.argv[1:]:
        raise ValueError("Unknown clean CI argument")
    import pytest
    from selfqa_feedback_loop import offline
    with offline():
        return int(pytest.main(["-q",*TESTS]))

if __name__=="__main__":
    raise SystemExit(main())
