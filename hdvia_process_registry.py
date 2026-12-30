"""Canonical HDVIA 1.0 organization and process registry.

Static responsibility and routing contracts only. This module does not
schedule work, collect sources, grant permissions or claim acceptance.
Keep the original process IDs and existing routing/legacy review semantics.
"""
from pathlib import Path

CAPABILITIES = (
    ("01", "knowledge", "Detect knowledge gaps", ("knowledge_gap_engine.py",)),
    ("02", "knowledge", "Discover source leads", ("source_auto_discovery_engine.py", "source_research_engine.py")),
    ("03", "knowledge", "Verify evidence", ("evidence_engine.py", "verification_policy_engine.py")),
    ("04", "knowledge", "Resolve entity and duplicate records", ("entity_resolution.py", "research_completion_ledger.py")),
    ("05", "knowledge", "Verify place images", ("image_entity_resolution.py",)),
    ("06", "knowledge", "Detect stale/change observations", ("knowledge_change_detector.py", "continuous_learning_worker.py")),
    ("07", "intelligence", "Plan research questions and feedback", ("question_brain.py", "research_brain.py", "adaptive_research_engine.py")),
    ("08", "intelligence", "Plan multi-stop journeys", ("journey_intelligence_2_4.py",)),
    ("09", "intelligence", "Travel weather, risk and alternatives", ("journey_data_fusion.py",)),
    ("10", "intelligence", "Evaluate knowledge and answers", ("self_qa_engine.py", "knowledge_health.py", "research_result_evaluator.py")),
    ("11", "ecosystem", "Guide verification", ("auto_verification_policy.py", "app.py")),
    ("12", "ecosystem", "Partner verification; Shopping manual", ("auto_verification_policy.py", "app.py")),
    ("13", "ecosystem", "License validity and review lifecycle", ("auto_verification_policy.py", "app.py")),
    ("14", "ecosystem", "Role and account moderation", ("app.py",)),
    ("15", "champion", "Question bank and review", ("championship.py",)),
    ("16", "champion", "Exam scheduling, scoring, integrity", ("championship.py",)),
    ("17", "champion", "Rankings and recognition", ("championship.py",)),
    ("18", "operations", "Parallel diagnostic coordination", (".github/workflows/hdvia-five-phase-parallel-qa.yml",)),
    ("19", "operations", "Detect errors and propose corrections", ("self_qa_engine.py", "release_qa.py")),
    ("20", "operations", "Monitor budgets, recovery and performance", ("scripts/safe_commit_sync.py", "release_qa.py")),
    ("21", "control", "Dependency scheduling and idempotency", ("hdvia_automation_control.py",)),
    ("22", "control", "Output quality and scope gates", ("hdvia_automation_control.py", "verification_policy_engine.py")),
    ("23", "control", "Resource and work limits", ("hdvia_automation_control.py",)),
    ("24", "control", "Checkpoint and recovery", ("hdvia_automation_control.py", "research_completion_ledger.py")),
    ("25", "control", "Measure progress and detect regressions", ("hdvia_automation_control.py", "knowledge_health.py")),
    ("26", "control", "Safety, pause and administrator boundaries", ("hdvia_automation_control.py", "auto_verification_policy.py")),
)

EVOLUTION_PROCESS_ID = "27"
RECOVERY_PROCESS_ID = "28"
EXTENSIONS = (
    (EVOLUTION_PROCESS_ID, "evolution", "PROJECT 180 supervised evolution planning"),
    (RECOVERY_PROCESS_ID, "operations", "Self-healing and bounded recovery planning"),
)


def process_identity_contract():
    """Metadata for readers. Persisted numeric IDs continue to use the registry."""
    return {
        "version": "hdvia-process-identity-v1",
        "registry": {
            EVOLUTION_PROCESS_ID: {"key": "supervised_evolution", "label_vi": "Tự tiến hóa có giám sát"},
            RECOVERY_PROCESS_ID: {"key": "bounded_recovery", "label_vi": "Tự khắc phục có giới hạn"},
        },
        "previous_brief_numbering": {"27": RECOVERY_PROCESS_ID, "28": EVOLUTION_PROCESS_ID},
    }

# Many-to-many capability map. These are review responsibilities, not
# claims that the processes are implemented or accepted.
ABILITY_GROUPS = {
    "recognition": ("04", "05", "14"),
    "reasoning": ("07", "08", "09"),
    "discovery": ("01", "02", "07"),
    "verification": ("03", "05", "11", "12", "13", "14", "15", "16", "22", "26"),
    "knowledge": ("01", "04", "06"),
    "memory": ("06", "24", "25"),
    "coordination": ("17", "18", "21"),
    "recovery": ("19", "24", "28"),
    "optimization": ("20", "23", "25"),
    "critique": ("10", "19", "22"),
    "technology": ("20", "23", "27"),
    "evolution": ("19", "26", "27", "28"),
}
PROCESS_IDS = tuple(f"{n:02d}" for n in range(1, 29))

# route, trigger, scope: do not imply full implementation or acceptance.
ROUTES = {
    "01": ("HOLD_SHARED_LEDGER", "DUE_RESEARCH", "Knowledge gap discovery"),
    "02": ("HOLD_SHARED_LEDGER", "DUE_RESEARCH", "Source discovery"),
    "03": ("HOLD_SHARED_LEDGER", "REVIEW", "Evidence verification"),
    "04": ("HOLD_SHARED_LEDGER", "REVIEW", "Identity and duplicate review"),
    "05": ("HOLD_SHARED_LEDGER", "REVIEW", "Image identity and rights"),
    "06": ("HOLD_SHARED_LEDGER", "DUE_RESEARCH", "Knowledge freshness"),
    "07": ("VERCEL_ADMIN_EVENT", "ADMIN_REQUEST", "Existing learning-loop planner; research hold retained"),
    "08": ("VERCEL_REQUEST", "USER_REQUEST", "Existing journey analysis"),
    "09": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Tracked weather only; other risk/route work on request"),
    "10": ("GITHUB_INDEPENDENT", "QA_RUN", "Independent answer evaluation"),
    "11": ("VERCEL_ADMIN_EVENT", "APPLICATION_REVIEW", "Guide verification; existing approval rules"),
    "12": ("VERCEL_ADMIN_EVENT", "APPLICATION_REVIEW", "Partner verification; Shopping manual"),
    "13": ("VERCEL_ADMIN_EVENT", "APPLICATION_REVIEW", "License lifecycle; periodic recheck is isolated QA only"),
    "14": ("VERCEL_ADMIN_EVENT", "ADMIN_REQUEST", "Role moderation; no automatic privilege changes"),
    "15": ("VERCEL_CHAMPIONSHIP_EVENT", "ADMIN_OR_EXAM", "Question bank review"),
    "16": ("VERCEL_CHAMPIONSHIP_EVENT", "EXAM_REQUEST", "Existing exam rules and scoring"),
    "17": ("VERCEL_CHAMPIONSHIP_EVENT", "EXAM_RESULT", "Rankings and recognition"),
    "18": ("GITHUB_INDEPENDENT", "QA_RUN", "Parallel technical diagnostics"),
    "19": ("GITHUB_INDEPENDENT", "QA_RUN", "Error review and patch proposals"),
    "20": ("GITHUB_INDEPENDENT", "QA_RUN", "Independent cost, performance and recovery audit"),
    "21": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Durable scheduled slot deduplication only"),
    "22": ("HOLD_SHARED_LEDGER", "REVIEW", "Scope and publication gates preserved"),
    "23": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Bounded weather and provider budget only"),
    "24": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Durable tick receipt; research checkpoint still held"),
    "25": ("GITHUB_INDEPENDENT", "QA_RUN", "Independent regression and progress"),
    "26": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Cron authentication and stop control; existing admin rules"),
    "27": ("PLAN_ONLY", "RELEASE_REVIEW", "Project 180 remains locked pending approval"),
    "28": ("PLAN_ONLY", "INCIDENT_REVIEW", "Bounded recovery proposals; no automatic repair or deploy"),
}

# Eight brain capabilities. Each has one accountable existing entry point.
# Support owners cover non-brain duties; they are not new AI engines.
BRAIN_OWNERS = {
    "recognition": "entity_resolution.py",
    "reasoning": "knowledge_cognition.py",
    "research": "intelligence_orchestrator.py",
    "verification": "evidence_engine.py",
    "knowledge": "knowledge_ledger.py",
    "memory": "memory_brain.py",
    "synthesis": "conversation_engine.py",
    "evaluation": "self_qa_engine.py",
}
SUPPORT_OWNERS = {
    "coordination": "hdvia_automation_control.py",
    "ecosystem": "app.py",
    "championship": "championship.py",
    "operations": "vercel_process_routing.py",
    "evolution": "hdvia_evolution_control.py",
}
# Each process has exactly one accountable responsibility. Other engines may
# participate; accountability is not authorization or a runtime implementation.
PROCESS_OWNER = {
    "01": "research", "02": "research", "03": "verification",
    "04": "recognition", "05": "recognition", "06": "knowledge",
    "07": "research", "08": "reasoning", "09": "reasoning",
    "10": "evaluation", "11": "ecosystem", "12": "ecosystem",
    "13": "ecosystem", "14": "ecosystem", "15": "championship",
    "16": "championship", "17": "championship", "18": "operations",
    "19": "evolution", "20": "operations", "21": "coordination",
    "22": "verification", "23": "coordination", "24": "memory",
    "25": "evaluation", "26": "coordination", "27": "evolution",
    "28": "operations",
}
# Brain capabilities and process ownership are distinct: answer synthesis is
# accountable for user-facing composition across 08/09/10, not a new process ID.
# These are interface boundaries to verify, NOT automatic execution edges.
BRAIN_HANDOFFS = (
    ("recognition", "reasoning", "resolved identity and requested scope"),
    ("reasoning", "research", "exact missing scope and research task"),
    ("research", "verification", "source-attributed candidate evidence"),
    ("verification", "knowledge", "reviewed versioned claim or explicit hold"),
    ("knowledge", "synthesis", "current admissible claim revisions"),
    ("reasoning", "synthesis", "answer plan and scope"),
    ("synthesis", "evaluation", "answer and evidence trace"),
    ("evaluation", "research", "unresolved knowledge gap"),
    ("research", "memory", "task and attempt receipts"),
    ("memory", "research", "current checkpoint and deduplication state"),
    ("evaluation", "evolution", "technical issue and exact revision"),
)


# Approved technology directions, not additional brains, processes or grants.
# Existing components are partial implementation anchors, not proof that a
# named research method (for example GraphRAG) has been implemented.
TECHNOLOGY_GROUPS = (
    ("01","reasoning",("recognition","research","evaluation"),("07","08","09","10"),
     ("intelligence_orchestrator.py","knowledge_cognition.py","cognitive_control.py","ai_gateway.py"),
     ("Adaptive reasoning","Metacognitive review","Rule-based reasoning"),
     ("Hybrid AI with model","Neuro-symbolic AI","Agentic AI execution")),
    ("02","knowledge",("recognition","reasoning","verification","research"),("01","02","03","04","06","07"),
     ("knowledge_layer.py","knowledge_ledger.py","knowledge_recognition.py","relationship_intelligence_engine.py",
      "source_auto_discovery_engine.py","source_research_engine.py"),
     ("Indexed evidence retrieval","Typed knowledge","Relationship inference","Source lead discovery"),
     ("Hybrid RAG","GraphRAG","Vector embedding and semantic search")),
    ("03","recognition",("reasoning","knowledge"),("04","06","08","09"),
     ("entity_resolution.py","temporal_entity_engine.py","entity_context_engine.py","journey_operations.py"),
     ("Entity context","Temporal scope","Geospatial route review"),
     ("Temporal knowledge graph","Geospatial intelligence extension")),
    ("04","synthesis",("recognition","evaluation"),("07","08","10"),
     ("language_interaction_engine.py","answer_focus.py","conversation_engine.py","cognitive_control.py"),
     ("Vietnamese token matching","Contextual language policy","Response planning"),
     ("Model-based NLU/NLG","Multilingual generation","Semantic language evaluation")),
    ("05","synthesis",("reasoning","verification","evaluation"),("07","08","10","22"),
     ("guide_structure.py","knowledge_cognition.py","deep_intelligence_review.py"),
     ("Discourse planning","Grounded narrative draft","Audience and duration adaptation"),
     ("Generative storytelling","Independent narrative quality benchmark")),
    ("06","reasoning",("synthesis","verification","operations"),("08","09","10","20"),
     ("journey_intelligence_2_4.py","journey_operations.py","journey_data_fusion.py","tour_briefing.py"),
     ("Journey and constraint review","Risk and decision support"),
     ("Constraint solver","Tour digital twin","Predictive model")),
    ("07","synthesis",("recognition","verification","evaluation"),("05","08","10","22","23"),
     ("image_entity_resolution.py","ai_gateway.py","guide_structure.py","language_interaction_engine.py"),
     ("Image identity review","Speech draft contract"),
     ("Multimodal model","Neural TTS","Speech-to-text","Prosody modeling","Streaming audio")),
    ("08","verification",("knowledge","synthesis","evaluation","ecosystem","championship"),
     ("03","05","06","10","11","12","13","14","15","22"),
     ("evidence_engine.py","source_freshness.py","cognitive_evidence_bridge.py","self_qa_engine.py",
      "auto_verification_policy.py","app.py","championship.py"),
     ("Evidence and provenance","Freshness review","Reflective coverage review",
      "Application and role checks","Question bank review"),
     ("Independent factual and semantic evaluation",)),
    ("09","coordination",("memory","operations","evaluation","championship"),("16","17","18","20","21","23","24","25","26","28"),
     ("hdvia_automation_control.py","knowledge_event_bus.py","research_completion_ledger.py","provider_budget.py",
      "championship.py"),
     ("Durable checkpoints","Event coordination","Bounded parallel execution","Recovery controls",
      "Exam attempt locking, scoring and individual results"),
     ("OpenTelemetry integration","Full runtime load and fault benchmark")),
    ("10","evolution",("research","evaluation","coordination","operations"),("07","19","20","25","26","27","28"),
     ("adaptive_research_engine.py","hdvia_evolution_control.py","research_result_evaluator.py","self_qa_engine.py"),
     ("Adaptive research planning","Supervised evolution","Paired benchmark policy"),
     ("MCP adapter","A2A adapter","Independent technology trials")),
)

# Reviewed implementation entrypoints for offline technical coverage.
# These are not evidence that a provider, model or process runs in production.
TECHNOLOGY_OFFLINE_ENTRYPOINTS = {
    "01": (("cognitive_control.py", "reconcile_model_review"),),
    "02": (("knowledge_layer.py", "search_knowledge"), ("knowledge_synthesis.py", "reviewed_two_hop_paths"),
           ("source_auto_discovery_engine.py", "SourceAutoDiscoveryEngine.discover"),
           ("source_research_engine.py", "SourceResearchEngine.collect")),
    "03": (("knowledge_cognition.py", "_typed_value"), ("knowledge_cognition.py", "_time_constraint")),
    "04": (("language_interaction_engine.py", "LanguageInteractionEngine.analyze"),),
    "05": (("knowledge_cognition.py", "build_guide_narrative"), ("guide_structure.py", "guide_delivery_review")),
    "06": (("journey_operations.py", "transfer_delay_scenarios"), ("journey_operations.py", "connected_delay_review")),
    "07": (("guide_structure.py", "speech_segment_drafts"),),
    "08": (("knowledge_claims.py", "has_public_evidence"), ("deep_intelligence_review.py", "quality_review"),
           ("auto_verification_policy.py", "assess"), ("app.py", "role_required"),
           ("championship.py", "register_championship.review_question_candidate")),
    "09": (("cognitive_control.py", "attach"), ("championship.py", "_score_attempt"),
           ("championship.py", "register_championship.submit_attempt")),
    "10": (("hdvia_evolution_control.py", "local_interoperability_review"), ("hdvia_evolution_control.py", "compare_technology_trial")),
}

def validate_technology_entrypoints(root):
    """Check that actual symbols exist, not just their owning files."""
    import ast
    root = Path(root)
    if set(TECHNOLOGY_OFFLINE_ENTRYPOINTS) != {row[0] for row in TECHNOLOGY_GROUPS}:
        raise ValueError("Technology entrypoint coverage mismatch")
    parsed = {}
    for gid, entries in TECHNOLOGY_OFFLINE_ENTRYPOINTS.items():
        if not entries or len(set(entries)) != len(entries):
            raise ValueError("Invalid technology entrypoints: " + gid)
        for path, symbol in entries:
            if path not in parsed:
                parsed[path] = ast.parse((root / path).read_text(encoding="utf-8"))
            body = parsed[path].body
            for name in symbol.split("."):
                node = next((n for n in body
                             if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                             and n.name == name), None)
                if node is None:
                    raise ValueError("Missing technology entrypoint: " + gid + " " + symbol)
                body = node.body
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                raise ValueError("Technology entrypoint must be callable: " + symbol)
    return True


def technology_inventory():
    """Return fresh, non-authorizing integration review rows."""
    owners=BRAIN_OWNERS | SUPPORT_OWNERS
    return [{"id":gid,"responsibility":owner,"owner_file":owners[owner],
             "participants":list(participants),"process_ids":list(processes),
             "component_files":list(files),"existing_component_anchors":list(anchors),
             "pending_technology_trials":list(trials),
             "offline_entrypoints":[{"file":p,"symbol":s} for p,s in TECHNOLOGY_OFFLINE_ENTRYPOINTS[gid]],
             "implementation_state":"PARTIAL_COMPONENTS_REVIEW_REQUIRED",
             "acceptance":"NOT_VERIFIED","execution_authorized":False,
             "data_acquisition_authorized":False,"provider_activation_authorized":False,
             "integration_authorized":False,"release_authorized":False}
            for gid,owner,participants,processes,files,anchors,trials in TECHNOLOGY_GROUPS]

def validate_technology_inventory(root):
    root=Path(root)
    owners=BRAIN_OWNERS | SUPPORT_OWNERS
    if tuple(row[0] for row in TECHNOLOGY_GROUPS)!=tuple(f"{i:02d}" for i in range(1,11)):
        raise ValueError("Technology group inventory mismatch")
    if {pid for row in TECHNOLOGY_GROUPS for pid in row[3]} != set(PROCESS_IDS):
        raise ValueError("Technology process coverage mismatch")
    for gid,owner,participants,processes,files,anchors,trials in TECHNOLOGY_GROUPS:
        if (owner not in owners or owner in participants or not participants
                or len(set(participants))!=len(participants)
                or not set(participants)<=set(owners)
                or not processes or len(set(processes))!=len(processes)
                or not set(processes)<=set(PROCESS_IDS)
                or not files or len(set(files))!=len(files)
                or not isinstance(trials, tuple) or not isinstance(anchors, tuple)
                or not anchors or not trials or set(anchors)&set(trials)):
            raise ValueError("Invalid technology group: "+gid)
        if any(not (root/path).is_file() for path in files):
            raise ValueError("Missing technology component: "+gid)
    validate_technology_entrypoints(root)
    return technology_inventory()


def owner_for(process_id):
    key = PROCESS_OWNER[process_id]
    return {"responsibility": key,
            "owner_file": (BRAIN_OWNERS | SUPPORT_OWNERS)[key]}

def process_inventory(root):
    """One complete inventory for existing planning and coordination callers.

    Extensions keep their original IDs and planning-only routes. Related
    files are not a claim of execution, quality or release authorization.
    """
    root=Path(root)
    definitions=(*CAPABILITIES,*(
        (pid,group,name,(owner_for(pid)["owner_file"],"hdvia_evolution_control.py"))
        for pid,group,name in EXTENSIONS))
    rows=[]
    for pid,group,name,paths in definitions:
        paths=list(dict.fromkeys((*paths,owner_for(pid)["owner_file"])))
        route,trigger,scope=ROUTES[pid]
        rows.append({"id":pid,"group":group,"name":name,"related_files":paths,
                     "missing_files":[p for p in paths if not (root/p).is_file()],
                     **owner_for(pid),"route":route,"trigger":trigger,"scope":scope,
                     "acceptance":"NOT_VERIFIED"})
    if tuple(row["id"] for row in rows)!=PROCESS_IDS:
        raise ValueError("Process inventory mismatch")
    return rows


def validate_registry(root):
    """Reject structural drift without implying runtime or release acceptance."""
    root = Path(root)
    ids = tuple(row[0] for row in CAPABILITIES + EXTENSIONS)
    if ids != PROCESS_IDS or set(ROUTES) != set(ids) or set(PROCESS_OWNER) != set(ids):
        raise ValueError("Process inventory mismatch")
    if (len(ABILITY_GROUPS)!=12 or any(not group or len(set(group))!=len(group)
                                       for group in ABILITY_GROUPS.values())
            or set(i for group in ABILITY_GROUPS.values() for i in group)!=set(ids)):
        raise ValueError("Legacy ability coverage mismatch")
    allowed_routes={"HOLD_SHARED_LEDGER","VERCEL_ADMIN_EVENT","VERCEL_REQUEST",
                    "VERCEL_NATIVE_PARTIAL","GITHUB_INDEPENDENT",
                    "VERCEL_CHAMPIONSHIP_EVENT","PLAN_ONLY"}
    if any(not isinstance(route,tuple) or len(route)!=3
           or not all(isinstance(value,str) and value.strip() for value in route)
           or route[0] not in allowed_routes
           for route in ROUTES.values()):
        raise ValueError("Invalid process route")
    if any((ROUTES[pid][0]=="PLAN_ONLY") != (pid in {"27","28"}) for pid in ids):
        raise ValueError("Planning-only boundary mismatch")
    owners = BRAIN_OWNERS | SUPPORT_OWNERS
    if len(BRAIN_OWNERS) != 8 or set(BRAIN_OWNERS) & set(SUPPORT_OWNERS):
        raise ValueError("Brain responsibility mismatch")
    if any(key not in owners for key in PROCESS_OWNER.values()):
        raise ValueError("Unassigned process owner")
    if (len(BRAIN_HANDOFFS) != 11
            or len({(a,b) for a,b,_ in BRAIN_HANDOFFS}) != len(BRAIN_HANDOFFS)
            or any(a not in BRAIN_OWNERS or b not in owners or a == b or not contract
                   for a, b, contract in BRAIN_HANDOFFS)):
        raise ValueError("Invalid handoff boundary")
    required = set(owners.values()) | {p for _, _, _, paths in CAPABILITIES for p in paths}
    missing = sorted(p for p in required if not (root / p).is_file())
    if missing:
        raise ValueError("Missing owner or implementation files: " + ", ".join(missing))
    technology=validate_technology_inventory(root)
    return {"technology_groups":len(technology),"brain_capabilities": len(BRAIN_OWNERS), "processes": len(ids),
            "handoff_contracts": len(BRAIN_HANDOFFS),
            "runtime_verified": False, "release_authorized": False}
