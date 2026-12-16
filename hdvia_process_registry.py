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

EXTENSIONS = (
    ("27", "evolution", "PROJECT 180 supervised evolution planning"),
    ("28", "operations", "Self-healing and bounded recovery planning"),
)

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
    "13": ("VERCEL_ADMIN_EVENT", "APPLICATION_REVIEW", "License lifecycle; scheduled recheck not established"),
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
    return {"brain_capabilities": len(BRAIN_OWNERS), "processes": len(ids),
            "handoff_contracts": len(BRAIN_HANDOFFS),
            "runtime_verified": False, "release_authorized": False}
