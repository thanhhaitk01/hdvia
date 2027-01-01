"""IAI request planning for the existing orchestrator. No worker dispatch or I/O."""
from hdvia_process_registry import PROCESS_IDS, PROCESS_OWNER, ROUTES

LAYERS = ("perception", "core", "adaptive_routing", "specialists", "memory",
          "scheduling", "evaluation")
REGIONS = {
    "cognition": ("recognition", "language", "semantics", "context", "reasoning", "planning"),
    "heritage": ("history", "culture", "religion", "beliefs", "people", "heritage"),
    "environment": ("geography", "boundaries", "weather", "climate", "routing", "nature"),
    "tourism": ("journeys", "narration", "food", "festivals", "services", "risk_alternatives"),
    "knowledge": ("images", "audio", "video", "relationships", "memory", "research"),
    "improvement": ("learning", "evaluation", "critique", "optimization", "recovery", "evolution"),
}
_PROCESSES = {
    "cognition": ("04", "07", "08", "10"),
    "heritage": ("01", "02", "03", "04", "06", "07", "10"),
    "environment": ("04", "06", "08", "09", "10"),
    "tourism": ("01", "03", "07", "08", "09", "10"),
    "knowledge": ("01", "02", "03", "05", "06", "07", "24"),
    "improvement": ("07", "10", *PROCESS_IDS[17:]),
}
# Only these recognized intents may contribute domain-specific review work.
_REVIEW = {
    "HISTORY": ("history",), "CULTURE": ("culture",), "RELIGION": ("religion",),
    "PEOPLE": ("people",), "ARCHITECTURE": ("heritage",), "HERITAGE": ("heritage",),
    "HERITAGE_INSCRIPTION": ("heritage",), "GEOGRAPHY": ("geography",),
    "DESTINATION": ("geography",), "ADMIN": ("boundaries",), "NATURE": ("nature",),
    "ROUTE": ("routing",), "WEATHER": ("weather", "risk_alternatives"),
    "RISK": ("risk_alternatives",), "PLAN_B": ("risk_alternatives",),
    "ITINERARY": ("journeys", "routing", "risk_alternatives"), "GUIDE_SCRIPT": ("narration",),
    "FOOD": ("food",), "FESTIVAL": ("festivals",), "SERVICE": ("services",),
    "PRICE": ("services",), "OPENING_HOURS": ("services",),
    "MEDIA": ("images",), "RELATIONSHIPS": ("relationships",),
}


def inventory():
    """Keep the registry authoritative, including non-conversation responsibilities."""
    return {pid: {"owner": PROCESS_OWNER[pid], "route": ROUTES[pid][0],
                  "regions": [k for k, members in _PROCESSES.items() if pid in members]}
            for pid in PROCESS_IDS}


def request_review(query, primary, intents, policy):
    requested = {primary, *intents}
    caps = {"recognition", "language", "context", "memory", "evaluation"}
    for intent in requested:
        caps.update(_REVIEW.get(intent, ()))
    if requested.intersection({"RELIGION", "CULTURE", "HISTORY", "GENERAL_QA"}):
        from knowledge_recognition import normalize
        text = " " + normalize(str(query or "")[:4096], fold=True) + " "
        if any(token in text for token in (" tin nguong ", " folk belief ", " folk beliefs ",
                                            " ancestor worship ", " tho cung to tien ")):
            caps.add("beliefs")
    fresh = policy["reasoning_strategy"] == "OPERATIONAL_REVIEW"
    processes = {"04", "03", "10"}
    if fresh:
        processes.add("06")
    if caps.intersection({"journeys", "routing"}):
        processes.add("08")
    if caps.intersection({"weather", "risk_alternatives"}):
        processes.add("09")
    if "images" in caps:
        processes.add("05")
    if not policy["stable_fast_path"]:
        caps.update(("planning", "reasoning"))
    return {"capabilities": sorted(caps), "requires_fresh_evidence": fresh,
            "review_processes": sorted(processes), "scope": "REQUEST_ONLY",
            "dispatch_authorized": False, "publication_authorized": False}


def offline_specialist_review(head, base, checkpoint, **inputs):
    """Explicit local CPU advisory entry; normal web request routing is unchanged."""
    from hdvia_neural import four_capabilities as four
    routes = {
        "source": (("01", "02", "03", "04", "06", "07"), four.rank_sources),
        "audio": (("10", "19", "22"), four.diagnose_audio),
        "forecast": (("08", "09", "10", "22"), four.forecast),
        "interface": (("18", "19", "20", "25", "26"), four.diagnose_interface),
    }
    if head not in routes:
        raise ValueError("Unknown offline specialist")
    processes, handler = routes[head]
    if not set(processes) <= set(PROCESS_IDS):
        raise ValueError("Missing canonical process")
    return {"head": head, "mode": "OFFLINE_SHADOW_ONLY",
            "review_processes": list(processes), "result": handler(base, checkpoint, **inputs),
            "dispatch_authorized": False, "publication_authorized": False,
            "deployment_authorized": False, "acceptance_credit": False}
