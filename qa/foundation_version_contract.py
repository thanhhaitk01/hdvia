"""Static 1.0 release-bundle compatibility contract, not release approval."""
from __future__ import annotations
import argparse
import hashlib
import json
from importlib.metadata import version as installed_version
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]

def require(condition, message):
    if not condition:
        raise ValueError(message)

def pins(lines):
    result = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)(\[[A-Za-z0-9_,.-]+\])?==([A-Za-z0-9_.+-]+)", line)
        require(match is not None, "Runtime dependency must be an exact pin")
        name, extras, value = match.groups()
        name = re.sub(r"[-_.]+", "-", name).lower()
        require(name not in result, "Duplicate runtime dependency: " + name)
        result[name] = (extras or "", value)
    return result

# Retired operational snapshots are recoverable from Git history, never
# packaged as current runtime state. The guard applies to a clean checkout,
# not a running workspace where new receipts may legitimately be generated.
RETIRED_STATE_FILES = ["data/acquisition/poi_review_queue.json","data/acquisition/smart_sync_state.json","data/acquisition/state.json","data/system/self_qa_report.json","data/staging/beta3/review_leads_2026-12-09.json","data/staging/beta3/transport_air_evidence_2026-12-10.json","data/staging/beta3/transport_bus_evidence_2026-12-10.json","data/staging/beta3/transport_rail_evidence_2026-12-10.json","data/staging/beta3/transport_source_leads_2026-12-09.json","data/staging/beta3/transport_water_evidence_2026-12-10.json"]
RETIRED_STATE_DIRS = ["data/system/workflow_state","data/staging/phase2-legacy"]

def validate_clean_packaged_state(root):
    root = Path(root)
    found = [p for p in RETIRED_STATE_FILES if (root / p).exists()]
    for folder in RETIRED_STATE_DIRS:
        found.extend(p.relative_to(root).as_posix()
                     for p in (root / folder).rglob("*") if p.is_file())
    require(not found, "Retired operational snapshots in candidate: " + ", ".join(sorted(found)))
    # Reject historical data in active intake containers. This gate is for
    # a pristine release checkout; runtime data belongs to separate storage.
    retired_references = ["data/admin_reorg_crosswalk_2025/part_01.json","data/admin_reorg_crosswalk_2025/part_02.json","data/admin_reorg_crosswalk_2025/part_03.json","data/admin_reorg_crosswalk_2025/part_04.json","data/admin_reorg_crosswalk_2025/part_05.json","data/admin_reorg_crosswalk_2025/part_06.json","data/maps/admin-effective-date-review-20261208.json","data/maps/admin-points-v1.candidate.geojson","data/maps/alternative-source-review-20261208.json","data/maps/boundary-official-crosscheck-20261208.json","data/maps/boundary-parent-consistency-20261208.json","data/maps/boundary-review-20261208.json","data/maps/boundary-review-v3-20261208.json","data/maps/destination-points-v1.candidate.geojson","data/maps/hdx-commune-name-variants-20261208.json","data/maps/hdx-final-gap-review-20261208.json","data/maps/hdx-independent-review-20261208.json","data/maps/physical-v1.candidate.geojson","data/maps/reference-tile-benchmark-20261208.json","data/maps/release-readiness-audit-20261208.json","data/maps/releases/approved-tiles.sqlite","data/maps/releases/tiles-review.json","data/maps/tourism-map-source-review-20261208.json","data/maps/tourism-official-discovery-seeds-20261208.json","data/maps/tourism-wikidata-seeds-v1.candidate.geojson","data/warehouse/admin_crosswalk_candidates/01.json","data/warehouse/admin_crosswalk_candidates/04.json","data/warehouse/admin_crosswalk_candidates/08.json","data/warehouse/admin_crosswalk_candidates/11.json","data/warehouse/admin_crosswalk_candidates/12.json","data/warehouse/admin_crosswalk_candidates/14.json","data/warehouse/admin_crosswalk_candidates/15.json","data/warehouse/admin_crosswalk_candidates/19.json","data/warehouse/admin_crosswalk_candidates/20.json","data/warehouse/admin_crosswalk_candidates/22.json","data/warehouse/admin_crosswalk_candidates/24.json","data/warehouse/admin_crosswalk_candidates/25.json","data/warehouse/admin_crosswalk_candidates/31.json","data/warehouse/admin_crosswalk_candidates/33.json","data/warehouse/admin_crosswalk_candidates/37.json","data/warehouse/admin_crosswalk_candidates/38.json","data/warehouse/admin_crosswalk_candidates/40.json","data/warehouse/admin_crosswalk_candidates/42.json","data/warehouse/admin_crosswalk_candidates/44.json","data/warehouse/admin_crosswalk_candidates/46.json","data/warehouse/admin_crosswalk_candidates/48.json","data/warehouse/admin_crosswalk_candidates/51.json","data/warehouse/admin_crosswalk_candidates/52.json","data/warehouse/admin_crosswalk_candidates/56.json","data/warehouse/admin_crosswalk_candidates/66.json","data/warehouse/admin_crosswalk_candidates/68.json","data/warehouse/admin_crosswalk_candidates/75.json","data/warehouse/admin_crosswalk_candidates/79.json","data/warehouse/admin_crosswalk_candidates/80.json","data/warehouse/admin_crosswalk_candidates/82.json","data/warehouse/admin_crosswalk_candidates/86.json","data/warehouse/admin_crosswalk_candidates/91.json","data/warehouse/admin_crosswalk_candidates/92.json","data/warehouse/admin_crosswalk_candidates/96.json","data/warehouse/assistant_curator_review_khamphadisan_batch_006.json","data/warehouse/assistant_curator_review_vietnam_tourism_map_batch_003.json","data/warehouse/assistant_curator_review_vietnam_tourism_map_batch_004.json","data/warehouse/historical_public_fact_receipts.json","data/warehouse/manual_publisher_recheck_20261215.json","data/warehouse/national_heritage_designation_receipts.json","data/warehouse/national_treasure_factual_receipts.json","data/warehouse/official_admin_reconciliation_2026-12-06_page1.json","data/warehouse/official_craft_candidate_metadata_20261215.json","data/warehouse/official_heritage_scoped_review_20261214.json","data/warehouse/official_register_metadata_review_20261215.json","data/warehouse/place_type_taxonomy_crosswalk_audit_v1.json","data/warehouse/poi_name_candidates_official_sources_batch_001.json","data/warehouse/poi_name_candidates_official_sources_batch_002.json","data/warehouse/poi_name_source_observations_batch_003.json","data/warehouse/poi_name_source_observations_batch_004.json","data/warehouse/poi_name_source_observations_batch_005.json","data/warehouse/poi_name_source_observations_batch_006.json","data/warehouse/poi_name_source_observations_batch_007.json","data/warehouse/poi_name_source_observations_batch_008.json","data/warehouse/poi_name_source_observations_batch_009.json","data/warehouse/poi_name_source_observations_batch_010.json","data/warehouse/poi_unlinked_observation_review_v1.json","data/warehouse/reviewed_heritage_depth_20261214.json","data/warehouse/vietnam_tourism_map_name_intake_index_v1.json"]
    require(not any((root / p).exists() for p in retired_references),
            "Retired reference payload in candidate")
    empty_containers = {"data/acquisition/event_reference_leads_v1.json":{"records":[]},"data/acquisition/wikidata_reference_extract_v1.json":{"records":[]},"data/warehouse/poi_name_candidates_v1.json":{"candidates":[]},"data/warehouse/coordinate_index.json":{"records":{}},"data/poi_name_catalog_candidates.json":{"names":[],"rejected_non_place_labels":[]},"data/warehouse/poi_identity_review_2026-12-06.json":{"decisions":[]},"data/maps/admin-index-v1.candidate.json":{"provinces":[],"communes":[],"source_blobs":[]},"data/warehouse/admin_crosswalk_candidates/index.json":{"files":[]}}
    for path, fields in empty_containers.items():
        payload = json.loads((root / path).read_text(encoding="utf8"))
        require(all(payload.get(k) == v for k,v in fields.items()),
                "Inherited reference payload: " + path)
    manifest = json.loads((root / "data/system/manifest.json").read_text(encoding="utf8"))
    require(manifest.get("stores") == {} and manifest.get("updated_at") is None,
            "Packaged manifest contains inherited operational state")
    return True

# Packaged operational knowledge must remain empty. Administrative
# reference catalog in seed_v2 is deliberately outside this claim.
EMPTY_KNOWLEDGE_FIELDS = {"data/warehouse/commune_catalog_2026.json":{"units":[],"count":0,"type_counts":{"Phường":0,"Xã":0,"Đặc khu":0},"data_as_of":None,"built_at":None,"verification_status":"PENDING_OFFICIAL_RECONCILIATION","official_reconciliation":{"official_row_crosscheck":"PENDING"}},"data/response_focus_examples_v1.json":{"records":[]},"data/knowledge_base.json":{"entries":[],"pending_review_entries":[],"source_review":{}},"data/warehouse/seed.json":{"destinations":[],"knowledge":[],"guide_scripts":[],"experiences":[],"media":[]},"data/warehouse/seed_v2.json":{"administrative":[],"destinations":[],"knowledge":[],"experiences":[],"weather_risk":[],"journeys":[],"market":[],"lineage":[]},"data/warehouse/khamphadisan_seed_2026.json":{"records":[]},"data/warehouse/typed_knowledge_seed_v3.json":{"records":[]},"data/staging/beta3/typed_knowledge_seed_v3.json":{"records":[]},"data/destination_media.json":{"destinations":{}},"data/warehouse/media_index.json":{"records":[]},"data/warehouse/reviewed_historical_hazards.json":{"records":[]},"data/warehouse/reviewed_official_hazard_alerts.json":{"records":[],"checked_at":None},"data/warehouse/auto_seed.json":{"legacy":{"destinations":[],"knowledge":[],"guide_scripts":[],"experiences":[],"media":[]},"core":{"administrative":[],"destinations":[],"knowledge":[],"experiences":[],"weather_risk":[],"journeys":[],"market":[],"lineage":[]}}}

def validate_empty_knowledge(root):
    root=Path(root)
    for path,fields in EMPTY_KNOWLEDGE_FIELDS.items():
        data=json.loads((root/path).read_text(encoding="utf8"))
        require(isinstance(data,dict) and all(data.get(k)==v for k,v in fields.items()),
                "Inherited operational knowledge: "+path)
    for path in ("data/warehouse/validated_knowledge.jsonl",
                 "data/warehouse/validated_knowledge.jsonl.sha256"):
        require(not (root/path).exists(),"Inherited published ledger: "+path)
    return True

def inspect(root=ROOT, *, installed=False):
    root = Path(root)
    release = (root / "VERSION").read_text(encoding="utf8").strip()
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf8"))["project"]
    package = json.loads((root / "package.json").read_text(encoding="utf8"))
    require(release == "1.0.0" and project["version"] == package["version"] == release,
            "Release metadata mismatch")
    python = (root / ".python-version").read_text(encoding="utf8").strip()
    require(python == "3.12" and project["requires-python"] == ">=3.12,<3.13",
            "Python runtime contract mismatch")
    dependencies = pins((root / "requirements.txt").read_text(encoding="utf8").splitlines())
    require(dependencies == pins(project["dependencies"]), "Runtime dependency declarations differ")
    require(dependencies, "Missing runtime dependencies")
    if installed:
        require(sys.version_info[:2] == (3,12), "Installed Python runtime mismatch")
        for name, (_, expected) in dependencies.items():
            require(installed_version(name) == expected, "Installed dependency mismatch: " + name)
        if dependencies.get("psycopg", ("",""))[0] == "[binary]":
            require(installed_version("psycopg-binary") == dependencies["psycopg"][1],
                    "Installed psycopg binary mismatch")
    from hdvia_process_registry import (
        validate_registry, BRAIN_OWNERS, SUPPORT_OWNERS, CAPABILITIES,
        ABILITY_GROUPS, PROCESS_IDS, BRAIN_HANDOFFS, technology_inventory,
    )
    registry = validate_registry(root)
    validate_clean_packaged_state(root)
    validate_empty_knowledge(root)
    # Hash actual files from this checkout, not component version labels.
    # Schema and protocol versions remain local to the respective engines.
    files = set(BRAIN_OWNERS.values()) | set(SUPPORT_OWNERS.values())
    files.update(p for _, _, _, paths in CAPABILITIES for p in paths)
    files.update(p for group in technology_inventory() for p in group["component_files"])
    files.update(entry["file"] for group in technology_inventory()
                 for entry in group["offline_entrypoints"])
    # Both ends of the request-to-research feedback handoff share the
    # same candidate fingerprint, including the explicit admission owner.
    files.update(("research_brain.py","knowledge_sync_engine.py",
                  "source_intake_contract.py","source_research_engine.py","source_registry.py",
                  "official_document_adapter.py",
                  "source_independence_engine.py","adaptive_research_policy.py",
                  "universal_connector_manager.py","source_policy_review.py",
                  "source_reference_catalog.py","official_source_discovery.py","memory_brain.py",
                  "intelligence_orchestrator.py","iai_core.py","knowledge_event_bus.py",
                  "scoped_article_research.py","research_completion_ledger.py",
                  "tests/test_scoped_article_research.py",
                  "data/acquisition/source_policy_review_v1.json",
                  "docs/HDVIA_1_0_0_MASTER_COMPLETION_PLAN.md",
                  "knowledge_synthesis.py","knowledge_claims.py",
                  "answer_presentation.py","language_core.py",
                  "tests/test_language_interaction_engine.py",
                  "tests/test_foundation_handoff.py",
                  "hdvia_research_feedback.py","tests/test_hdvia_automation_control.py",
                  "qa/unified_review_feedback.py","qa/frozen_answer_scope.py","tests/test_hdvia_evolution_control.py",
                  "tests/test_knowledge_ledger_postgres.py","qa/evolution_safety.py","qa/evolution_patch_trial.py",
                  "tests/test_foundation_ci_scope.py","tests/test_championship_rules.py"))
    files.update(("VERSION","pyproject.toml","package.json","requirements.txt",
                  ".python-version","vercel.json","hdvia_process_registry.py",
                  "cognitive_control.py","deep_intelligence_review.py","cognitive_evidence_bridge.py",
                  "provider_budget.py","ai_gateway.py",
                  "historical_province_references.py","national_heritage_designations.py",
                  "national_treasure_references.py",
                  "internet_acquisition_pipeline.py","knowledge_layer.py","knowledge_ledger.py","knowledge_cognition.py",
                  "task_checkpoint_store.py","qa/foundation_version_contract.py",
                  "qa/phase1_regression.py","qa/selfqa_review_batch_import.py",
                  "vercel_automation_tick.py","hdvia_checkpoint_recovery.py","research_task_admission.py",
                  "continuous_learning_worker.py","qa/clean_foundation_ci.py","qa/clean_foundation_research.py",
                  "qa/clean_foundation_monitor.py","autonomous_learning_memory.py",
                  "research_evidence_ledger.py","adaptive_research_engine.py",
                  "qa/preview_unified_preflight.py","qa/preview_security_gate.py","qa/preview_governance.py",
                  "qa/checkpoint_transition.py","qa/preview_unified_cycle.py","qa/unified_cycle_pair.py",
                  "qa/guide_license_cycle.py",
                  "tests/test_phase1_regression.py","qa_candidate_tests/test_issue64_runtime.py",
                  "qa/frozen_answer_scope.py","qa/completed_research_answer_review.py",
                  "hdvia_automation_coordinator.py","knowledge_recognition.py","coverage_registry.py",
                  "destination_catalog.py","province_data.py","answer_focus.py","production_knowledge_reader.py",
                  "data_core.py","data_core_bridge.py","relationship_intelligence_engine.py",
                  "guide_structure.py","self_qa_loop.py","tests/test_foundation_strengthening.py",
                  "qa/guide_scenario_review.py","qa/guide_fixture_benchmark.py","tests/test_guide_scenario_review.py",
                  "qa/guide_curriculum.py","tests/test_guide_curriculum.py",
                  "chat_context.py","tests/test_chat_context.py","adaptive_content.py",
                  "tests/test_adaptive_content.py","narration_drafts.py","db_migrations.py",
                  "geo_temporal_intelligence.py","api_adapters.py","public_apis.py",
                  "journey_data_fusion.py","map_release.py","map_tile_release.py","basemap_provider.py",
                  "basemap_private_bundle.py","qa/build_private_vector_bundle.py","qa/private_vector_integration.py",
                  "qa/private_vector_quota_fixture.sql","qa/map_quota_rehearsal_20261221.sql",
                  "qa/private_pack_admission.py","qa/private_map_packaging_audit.py",".vercelignore",
                  "static/hdvia-journey-map.js","static/hdvia-workspace-a.js","static/hdvia-workspace-a.css",
                  "templates/journey.html","templates/base.html","tests/test_vector_basemap.py",
                  "qa/basemap_fixture.py","qa/reviewed_map_browser.py",
                  "static/vendor/maplibre-5.24.2/maplibre-gl-csp.js",
                  "static/vendor/maplibre-5.24.2/maplibre-gl-csp-worker.js",
                  "static/vendor/maplibre-5.24.2/maplibre-gl.css","static/vendor/maplibre-5.24.2/LICENSE.txt",
                  "conversation_engine.py","journey_operations.py","tour_briefing.py",
                  "tests/test_journey_data_fusion_1148.py","tests/test_open_api_orchestrator_1145.py",
                  "tests/test_answer_scope_regression.py","tests/test_foundation_version_contract.py",
                  "tests/test_tour_route_geometry.py","tests/test_tour_briefing.py",
                  "scripts/map_route_crossing.py","tests/test_spatial_route_review.py",
                  "tests/test_workspace_a.py","tests/test_guide_followup.py",
                  "qa_candidate_tests/test_integrated_specialist_focus.py",
                  "administrative_crosswalk_review.py","official_authority_review.py",
                  "reviewed_official_register_metadata.py",
                  "tests/test_adaptive_policy.py","tests/test_administrative_crosswalk_review.py",
                  "tests/test_1_0_consolidation_boundaries.py","tests/test_answer_language_audit.py",
                  "tests/test_100k_tourism_questions.py",
                  "journey_engine/engine.py","tests/test_journey_vietnam_coverage.py",
                  "qa/workflow_inventory_v1.json","tests/test_workflow_inventory.py",
                  "tests/test_guide_chronology.py","tests/test_guide_structure.py",
                  "tests/test_forecast_cooldown.py","tests/test_public_provider_resilience.py",
                  "tests/test_qa62_repair.py","tests/test_api_live_contract_1252.py",
                  "tests/test_connect_foundation.py","qa/dual_model_lab.py",
                  "tests/test_dual_model_lab.py","tests/test_smart_knowledge_acquisition.py",
                  "national_reference_discovery.py","tests/test_national_reference_discovery.py",
                  "tests/test_narration_packet.py","tests/test_learning_closure_history.py",
                  "tests/test_journey_issue59.py","tests/test_autonomous_intelligence_2_2.py",
                  "tests/test_user_tour_posters.py","tests/test_journey_realworld_matrix.py",
                  "tests/conftest.py","journey_engine/transport_site_review.py",
                  ".github/workflows/hdvia-clean-foundation-1-0.yml"))
    # Phase 2 review receipts bind the changed consumers and their synthetic
    # contracts to the same candidate as the inherited foundation.
    files.update(("guide_request_policy.py","guide_composition.py","image_entity_resolution.py","media_acquisition.py",
                  "media_warehouse.py","validation_brain.py","knowledge_promotion_engine.py",
                  "knowledge_integrity.py","qa/guide_fixture_benchmark.py","tests/test_preview_governance.py",
                  "tests/test_phase2_cognition_context.py","tests/test_phase2_journey_schedule.py",
                  "tests/test_phase2_knowledge_security.py","tests/test_phase2_media_integrity.py",
                  "tests/test_phase2_narration.py","tests/test_guide_claim_trace.py",
                  "tests/test_phase2_operations_followup.py","tests/test_public_api_response_sanitization.py",
                  "qa_candidate_tests/test_phase2_media_publication.py",
                  "qa_candidate_tests/test_specialist_intelligence_holdout.py",
                  "qa_candidate_tests/test_phase2_security_handoff_holdout.py",
                  "tests/test_reviewed_route_context.py","tests/test_phase2_tour_activity_budget.py",
                  "qa_candidate_tests/test_phase2_image_subject_contract.py",
                  "static/hdvia-journey-chat.js"))
    # The bundled recognition/reference inputs affect identity and topic
    # routing even when the operational knowledge stores are empty.
    files.update(("data/recognition_seed_v3.json",
                  "data/warehouse/commune_catalog_2026.json",
                  "data/warehouse/poi_identity_review_2026-12-06.json",
                  "data/province_catalog_2025.json","data/province_catalog_2026.json",
                  "data/knowledge_taxonomy_v3.json","data/knowledge_deep_facets_v1.json"))
    files.update(("release_identity.py","tests/test_release_identity.py"))
    files.update(("journey_intelligence_2_4.py", "tests/test_journey_image_suggestions.cjs",
                  "tests/test_administrative_parent_integrity.py", "tests/test_knowledge_effective_publication.py",
                  "tests/test_specialist_journey_focus.py", "tests/test_supplied_weather_plan.py",
                  "tests/test_journey_form_retention.py"))
    files.update(p.relative_to(root).as_posix() for p in (root/"migrations").glob("*.sql"))
    hashes = {p: hashlib.sha256((root/p).read_bytes()).hexdigest() for p in sorted(files)}
    fingerprint = hashlib.sha256(json.dumps(hashes,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return {"release":release,"python":python,"runtime_dependencies":dependencies,
            "installed_versions_checked":installed,
            "technology_groups":registry["technology_groups"],
            "brain_capabilities":registry["brain_capabilities"],
            "support_departments":len(SUPPORT_OWNERS),"ability_groups":len(ABILITY_GROUPS),
            "processes":len(PROCESS_IDS),"handoff_contracts":len(BRAIN_HANDOFFS),
            "files_hashed":len(hashes),"bundle_sha256":fingerprint,
            "retired_operational_state_absent":True,
            "runtime_verified":False,"release_authorized":False}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--installed",action="store_true")
    args = parser.parse_args()
    print("HDVIA_FOUNDATION_VERSION " + json.dumps(inspect(installed=args.installed),sort_keys=True))

if __name__ == "__main__":
    main()
