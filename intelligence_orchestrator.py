"""HDVIA Beta 2.2 Unified Autonomous Intelligence Orchestrator."""
from __future__ import annotations
from typing import Any,Dict,Iterable
from contextlib import nullcontext
from copy import deepcopy
from question_brain import QuestionBrain
from research_brain import ResearchBrain
from validation_brain import ValidationBrain
from memory_brain import MemoryBrain
from knowledge_gap_engine import KnowledgeGapEngine
from learning_priority_engine import LearningPriorityEngine, balance_ranked, BALANCED_POLICY, OPERATIONAL_DOMAINS
from knowledge_health import KnowledgeHealth
from source_research_engine import SourceResearchEngine
from evidence_engine import EvidenceEngine
from adaptive_research_engine import AdaptiveResearchEngine
from knowledge_promotion_engine import KnowledgePromotionEngine
from research_result_evaluator import ResearchResultEvaluator
from knowledge_event_bus import KnowledgeEventBus
from autonomous_learning_memory import AutonomousLearningMemory
from research_completion_ledger import ResearchCompletionLedger
from source_auto_discovery_engine import SourceAutoDiscoveryEngine
from knowledge_sync_engine import KnowledgeSyncEngine
from entity_capability_engine import EntityCapabilityEngine
from data_applicability_engine import DataApplicabilityEngine
from source_expansion_engine import SourceExpansionEngine
from entity_context_engine import EntityContextEngine
from relationship_intelligence_engine import RelationshipIntelligenceEngine
from temporal_entity_engine import TemporalEntityEngine
from historical_context_engine import HistoricalContextEngine
from journey_intelligence_2_4 import JourneyIntelligence24
from knowledge_depth_engine import KnowledgeDepthEngine
from internet_acquisition_pipeline import run as run_internet_pipeline
from research_evidence_ledger import ResearchEvidenceLedger
from language_interaction_engine import LanguageInteractionEngine
VERSION="2.4.2"

# Shared request policy. Specialized handlers retain their existing context
# and safety checks; the CNS and application use the same route decision.
STABLE_INTENTS = frozenset({"DESTINATION", "TOURISM", "HISTORY", "CULTURE", "FOOD",
 "GUIDE_SCRIPT", "GEOGRAPHY", "ADMIN", "RELIGION", "ARCHITECTURE", "NATURE",
 "PEOPLE", "ECONOMY", "FESTIVAL"})
LIVE_INTENTS = frozenset({"WEATHER", "CURRENT_STATUS", "CURRENT_EVENTS", "ROUTE",
 "RISK", "PLAN_B", "ITINERARY", "OPENING_HOURS", "PRICE"})

# Advisory responsibilities for already recognized intent. These names are
# local review roles, not executable tool identifiers. Live roles still need
# their own evidence, entity applicability, and provider authorization.
INTENT_REVIEW_ROLES = {
 "GUIDE_SCRIPT":("KnowledgeIntelligence","EvidenceEngine","GuideNarration","LanguageReview","AnswerEvaluation"),
 "HISTORY":("HistoricalContextEngine","KnowledgeIntelligence","EvidenceEngine"),
 "CULTURE":("KnowledgeIntelligence","EvidenceEngine"),
 "ARCHITECTURE":("KnowledgeIntelligence","EvidenceEngine"),
 "RELIGION":("KnowledgeIntelligence","EvidenceEngine"),
 "FOOD":("KnowledgeIntelligence","EvidenceEngine"),
 "PEOPLE":("HistoricalContextEngine","KnowledgeIntelligence","EvidenceEngine"),
 "WEATHER":("LiveWeather","Risk/PlanB"),
 "ROUTE":("Route/Distance",),
 "RISK":("Risk/PlanB",),
 "PLAN_B":("Risk/PlanB",),
 "ITINERARY":("JourneyPlanning","Route/Distance","Risk/PlanB"),
 "CURRENT_STATUS":("LiveData/CurrentStatus",),
 "CURRENT_EVENTS":("LiveData/CurrentStatus",),
 "OPENING_HOURS":("LiveData/CurrentStatus",),
 "PRICE":("LiveData/CurrentStatus",),
}

def intent_review_roles(primary, intents):
 # Preserve first occurrence order and ignore unknown or malformed intents.
 accepted=tuple(dict.fromkeys(i for i in (primary,*tuple(intents or ()))
                   if isinstance(i,str) and i in INTENT_REVIEW_ROLES))
 roles=list(dict.fromkeys(role for i in accepted for role in INTENT_REVIEW_ROLES[i]))
 return {"policy":"RECOGNIZED_INTENT_ADVISORY_V1","intents":list(accepted),
         "roles":roles,"scope":"REQUEST_LEVEL_ONLY","dispatch_authorized":False,
         "external_calls_authorized":False,"publication_authorized":False}

def request_route(primary, intents, *, query=None, creates_itinerary=None):
 # Preserve the existing specialist execution boundary. Classify reasoning
 # effort independently from provider access; a deep stable question does
 # not need a synthetic itinerary or an external model call.
 requested=tuple(dict.fromkeys(i for i in (primary,*tuple(intents or ())) if i))
 journey=primary in {"ITINERARY","ROUTE","RISK","PLAN_B"}
 if query is not None:
  from journey_operations import explicit_tour_request, supplied_tour
  creates_itinerary = bool(explicit_tour_request(query) or supplied_tour(query))
 if creates_itinerary is not None:
  journey = (primary != "ITINERARY" and journey) or creates_itinerary
 fast=primary in STABLE_INTENTS and not any(i in LIVE_INTENTS for i in requested)
 mode=("OPERATIONAL_REVIEW" if journey or any(i in LIVE_INTENTS for i in requested)
       else "COMPOUND_EVIDENCE_REVIEW" if len(requested)>1
       else "DIRECT_EVIDENCE_REVIEW" if fast else "SCOPE_REVIEW")
 return {"journey_like":journey,"stable_fast_path":fast,
         **({"creates_itinerary":creates_itinerary} if creates_itinerary is not None else {}),
         "reasoning_strategy":mode,
         "policy_version":"1.0-request-route-v1"}

class IntelligenceOrchestrator:
 VERSION=VERSION
 def __init__(self,root,*,runtime_root=None):
  self.memory=MemoryBrain(root,runtime_root=runtime_root)
  self.language=LanguageInteractionEngine()
  root=self.memory.path.parents[2]
  self.runtime_root=root
  self.questions=QuestionBrain(); self.research=ResearchBrain(); self.validation=ValidationBrain(); self.gaps=KnowledgeGapEngine(); self.priority=LearningPriorityEngine(); self.health_engine=KnowledgeHealth(); self.collector=SourceResearchEngine(); self.evidence=EvidenceEngine(); self.adaptive=AdaptiveResearchEngine(); self.promoter=KnowledgePromotionEngine(root); self.evaluator=ResearchResultEvaluator(); self.events=KnowledgeEventBus(root); self.learning_memory=AutonomousLearningMemory(root); self.completion_ledger=ResearchCompletionLedger(root); self.source_discovery=SourceAutoDiscoveryEngine(self.collector); self.knowledge_sync=KnowledgeSyncEngine(root); self.capabilities=EntityCapabilityEngine(); self.applicability=DataApplicabilityEngine(); self.source_expansion=SourceExpansionEngine(__import__("source_registry",fromlist=["SOURCES"]).SOURCES,self.collector.connector_manager); self.context=EntityContextEngine(); self.relationships=RelationshipIntelligenceEngine(); self.temporal=TemporalEntityEngine(); self.historical=HistoricalContextEngine(); self.journey24=JourneyIntelligence24(); self.depth=KnowledgeDepthEngine(); self.evidence_ledger=ResearchEvidenceLedger(root)

 def request_support(self, number, request, *, allowed, current_release, verified, stop):
  """Explicit internal advisory call; no guest route or automatic action."""
  from support_agents import review
  return review(number, request, allowed=allowed, current_release=current_release,
                verified=verified, stop=stop)

 def review_catalog_question(self, place, domain, question, sources):
  """Run one supervised public research task with the shared learning memory."""
  from continuous_learning_worker import run_once

  routing = self.plan_user_query(question, [{"entity": place["name"], "question": question}])
  task, = self.research.plan([{
   "entity": place["name"], "entity_id": "dst:" + place["slug"],
   "question": question, "domain": domain, "publication_policy": "REVIEW_REQUIRED",
   "curator_approved_for_publication": False,
  }], max_tasks=1)
  task.update(review_lane=True, review_source_allowlist=sources, catalog_reference_review=True)
  task["reference_leads"] = list(dict.fromkeys([
   *task["reference_leads"], *self.memory.reference_ids_for_task(task),
  ]))
  run = self.execute_research_cycle({"research": {"tasks": [task]}},
                                    max_tasks=1, source_limit=2, followup_task_limit=3)
  collected = next(iter(run["collected"]), {})
  pipeline = collected.get("internet_pipeline", {})
  fetch = pipeline.get("fetch", {})
  receipts = [
   {**{key: row.get(key) for key in ("source", "status_code", "status", "fetched_at")},
    "reference_ids": (row.get("data") or {}).get("reference_ids", [])}
   for row in fetch.get("sources", [])
  ]
  if collected:
   self.memory.remember_task({**task, "catalog_reference_receipts": receipts,
                              "next_task_ids": [row["task_id"] for row in run["next_tasks"]]})
  learning_count = 0
  if run["next_tasks"]:
   learning_count = run_once(run["next_tasks"], sandbox_root=self.runtime_root, task_cap=3)["task_count"]
  return {
   "ok": True, "task_id": task["task_id"], "publication_authorized": False,
   "execution": {
    "executed_tasks": run["executed_tasks"], "skipped_completed": run["skipped_completed_tasks"],
    "evidence_status": pipeline.get("state"), "promotion": pipeline.get("promotion", {}).get("reason"),
    "evidence_records": run["evidence_records_written"], "published": run["promoted_claims"],
    "followup_tasks": run["next_research_tasks"], "learning_queue": learning_count,
    "evaluation": collected.get("evaluation"), "routing_stage": routing["stage"],
    "providers": receipts,
   },
  }

 def advance_catalog_review(self, task_id, *, max_steps=2):
  """Resume one retained task through at most two durable stages."""
  if type(max_steps) is not int or not 1 <= max_steps <= 2:
   raise ValueError("One or two advance steps required")
  shared = getattr(self.memory, "_shared", None)
  if shared is None:
   return self._advance_catalog_review(task_id, max_steps=max_steps)
  if not isinstance(task_id, str) or not task_id:
   raise ValueError("Missing catalog task identity")
  with shared.catalog_execution_guard(task_id) as acquired:
   if not acquired:
    return {"ok":False,"task_id":task_id,"stage":"BUSY","provider_attempts":0,
            "steps_run":0,"publication_authorized":False,"research_complete":False,
            "advance_status":"HOLD_CONCURRENT_WORK"}
   return self._advance_catalog_review(task_id, max_steps=max_steps)

 def _advance_catalog_review(self, task_id, *, max_steps):
  self.memory.refresh()
  task = self.memory.data.get("tasks", {}).get(task_id)
  if not task or task.get("catalog_reference_review") is not True or "next_task_ids" not in task:
   return None
  if task.get("advance_receipt"):
   return {**task["advance_receipt"],"stage":"COMPLETE","replayed":True,
           "provider_attempts":0,"steps_run":0}
  checkpoint = task.get("advance_checkpoint") or {}
  assessment = checkpoint.get("assessment")
  attempts = steps = 0
  if assessment is None:
   assessment = self.collector.review_catalog_reference(task)
   if assessment["status"] not in {"NO_RETAINED_REFERENCE","SOURCE_POLICY_HOLD"}:
    attempts = 1
   if assessment["status"] == "NO_RETAINED_REFERENCE":
    rejected = next((row["status_code"] for row in task.get("catalog_reference_receipts", [])
                     if row.get("status_code") in {401,403,429,503}), None)
    if rejected:
     assessment = {"status":"REFERENCE_UNAVAILABLE","http_status":rejected}
   if assessment["status"] not in {"REFERENCE_UNAVAILABLE","SOURCE_POLICY_HOLD"}:
    # Record the source response before publishing a local sync event.
    # A restart during indexing can finish the same revision offline.
    checkpoint = {"assessment":assessment,"synced":False}
    task = self.memory.remember_task({**task,"advance_checkpoint":checkpoint})

  receipt = {"ok":True,"task_id":task_id,"assessment":assessment,"publication_authorized":False,
             "stage":"SOURCE_REVIEW_PENDING","sync_processed":0,"evidence_records":0,
             "followup":None,"replayed":False,"research_complete":False,
             "advance_status":"WAITING_CLAIM_REVIEW"}
  if not checkpoint:
   return {**receipt,"provider_attempts":attempts,"steps_run":1}
  if not checkpoint["synced"]:
   synced, evidence_records = self._sync_catalog_assessment(task, assessment)
   checkpoint = {**checkpoint,"synced":True}
   task = self.memory.remember_task({**task,"advance_checkpoint":checkpoint})
   receipt.update(sync_processed=synced,evidence_records=evidence_records)
   steps = 1

  receipt.update(stage="FOLLOWUP_PENDING",provider_attempts=attempts,steps_run=steps)
  if steps == max_steps:
   return receipt

  candidates = self.memory.data["tasks"]
  followups = [candidates.get(key, {}) for key in task["next_task_ids"]]
  followup = next((row for row in reversed(followups)
                   if row.get("parent_task_id") == task_id and row.get("publication_policy") == "REVIEW_REQUIRED"), None)
  if followup:
   bounded = {**followup,"review_lane":True,"review_source_allowlist":task["review_source_allowlist"][:1],
              "catalog_reference_review":True,"curator_approved_for_publication":False}
   result = self.execute_research_cycle({"research":{"tasks":[bounded]}},
                                        max_tasks=1,source_limit=1,generate_followups=False)
   row = next(iter(result["collected"]), {})
   pipeline = row.get("internet_pipeline", {})
   sources = pipeline.get("fetch",{}).get("sources",[])
   reference_count = sum(len((source.get("data") or {}).get("reference_ids") or [])
                         for source in sources if source.get("ok") is True)
   receipt["followup"] = {"task_id":bounded["task_id"],"depth_level":bounded.get("depth_level"),
                          "evidence_status":pipeline.get("state"),"published":result["promoted_claims"],
                          "provider_statuses":[source["status_code"] for source in sources],
                          "reference_count":reference_count,"claim_verified":False}
   receipt.update(provider_attempts=attempts + len(sources),steps_run=steps + 1)
   if not reference_count:
    return {**receipt,"advance_status":"HOLD_NO_NEW_REFERENCE"}
  else:
   return {**receipt,"advance_status":"HOLD_NO_PENDING_FOLLOWUP"}
  # COMPLETE describes only this bounded reference step, never factual approval.
  receipt["stage"] = "COMPLETE"
  self.memory.remember_task({**task,"advance_receipt":receipt})
  return receipt

 def _sync_catalog_assessment(self, task, assessment):
  if assessment["status"] == "EXACT_TITLE_REVIEW_REQUIRED":
   entry = {**assessment,"task_id":task["task_id"],"entity_id":task["entity_id"],"domain":task["domain"]}
   if getattr(self.knowledge_sync,"_shared",None) is not None:
    entry.update({k:task.get(k) for k in ("question","question_id","topic_id","related_entity_id","candidate_id")})
   evidence = self.evidence_ledger.record(task, [{
       "source":"wikipedia","source_family":"wikimedia","revision_id":entry["revision"],
       "source_url":"https://vi.wikipedia.org/w/index.php?oldid="+str(entry["revision"]),
       "value":{key:entry[key] for key in ("title","page_id","revision","reference_only")},
   }],status="CANDIDATE_REVIEW")
   if "evidence_ids" in evidence:
    evidence_id, = evidence["evidence_ids"]
    return self.knowledge_sync.stage_shared_catalog_reference(entry, evidence_id), evidence["written"]
   self.events.publish("CATALOG_REFERENCE_REVIEWED",entry)
   return self.knowledge_sync.sync()["processed"], evidence["written"]
  return 0, 0

 def answer_reference(self, question, recognition):
  """Read an exact question/entity reference pointer from the synced index."""
  from research_brain import task_identity
  from knowledge_ledger import LedgerUnavailable
  entities = recognition.get("entities") or []
  if len(entities) != 1 or recognition.get("ambiguities"):
   return None
  entity = entities[0]
  domains = ("HISTORY","ARCHITECTURE","CULTURE","TOURISM","FOOD","RELIGION","NATURE","GEOGRAPHY","DESTINATION")
  task_ids = (task_identity({"entity_id":entity["entity_id"],"domain":domain,"question":question}) for domain in domains)
  try:
   row = self.knowledge_sync.select_conversation_reference(task_ids, entity_id=entity["entity_id"])
  except (OSError, ValueError, TimeoutError, LedgerUnavailable):
   return None  # Do not disrupt the ordinary answer when audit storage is unavailable.
  if row is None:
   return None
  return {"title":entity["name"],"source_url":"https://vi.wikipedia.org/w/index.php?oldid="+str(row["revision"]),
          "status":"REVIEW_REQUIRED","verified":False,"publication_authorized":False}
 def plan_user_query(self,query:str,entities:Iterable[Dict[str,Any]]=(), *, primary_intent=None, intents=())->Dict[str,Any]:
  """Pure query-routing contract: every user query passes the CNS before specialist engines.
  This method does not persist memory, collect external data, or mutate knowledge.
  """
  q=" ".join(str(query or "").strip().split())
  supplied=list(entities or [])
  if not supplied:
   supplied=[{"entity":q,"name":q,"question":q}]
  context=[]; capabilities=[]; temporal=[]; relationships=[]; dispatch=[]
  for e in supplied:
   name=str(e.get("entity") or e.get("name") or q)
   question=str(e.get("question") or q)
   et=e.get("entity_type")
   ctx=self.context.classify(name,question,et,description=str(e.get("description") or ""))
   cap=self.capabilities.plan(name,question,et,description=str(e.get("description") or ""))
   tmp=self.temporal.analyze(name,question)
   # Carry the resolver's identity as routing metadata. Never create a
   # canonical ID from a label or treat this planning step as verification.
   eid=e.get("entity_id")
   identity={"entity_id":eid} if isinstance(eid,str) and eid.strip() else {}
   context.append({**ctx,**identity}); capabilities.append({**cap,**identity}); temporal.append({**tmp,**identity})
   dispatch.append({"entity":name,**identity,"entity_type":cap.get("entity_type") or ctx.get("entity_type"),"specialists":self._specialists_for(cap,ctx,question)})
  relationships=self.relationships.infer(context)
  result={"version":VERSION,"query":q,"stage":"DISCOVER→ENTITY→CONTEXT→CAPABILITY→ROUTING","context_profiles":context,"capability_plans":capabilities,"temporal_profiles":temporal,"relationships":relationships,"specialist_dispatch":dispatch,"mandatory":True}
  if primary_intent is not None:
   # Materialize once so a generator cannot give the two planners different
   # intent sets. Roles are request-level only; do not attach global intent
   # to every entity or change the existing specialist execution route.
   intents=tuple(intents or ())
   result["request_route"]=request_route(primary_intent, intents)
   result["intent_review"]=intent_review_roles(primary_intent,intents)
  # Preview callers retain the same optional profile contract. The normal
  # request path independently catches a language failure.
  import os
  if os.environ.get("HDVIA_BETA3_COGNITION_PREVIEW","0")=="1":
   try:
    profile=self.language.analyze(q)
    result["language_profile"]=profile
    result["communication_policy"]=profile["response_strategy"]
   except Exception:
    result["language_review"]={"state":"HOLD_LANGUAGE_REVIEW",
                               "external_calls":0,"route_override":False}
  return result

 def begin_user_request(self, query, entities, *, primary_intent, intents, creates_itinerary=None):
  """One route decision, with the existing specialist fallback preserved."""
  intents=tuple(intents or ())
  from iai_core import request_review
  policy=request_route(primary_intent,intents,creates_itinerary=creates_itinerary)
  try:
   cns=self.plan_user_query(query,entities)
  except Exception as exc:
   cns={"version":VERSION,"query":query,"stage":"CNS_DEGRADED","mandatory":False,"error":type(exc).__name__}
  cns["request_route"]=policy
  cns["iai"]=request_review(query,primary_intent,intents,policy)
  # Keep the advisory role inventory even if keyword planning degrades.
  cns["intent_review"]=intent_review_roles(primary_intent,intents)
  # The local language classifier belongs to the ordinary request path,
  # not only the historical preview lane. Its suggestions cannot override
  # the specialist route or invoke translation/model providers.
  try:
   if "language_profile" not in cns:
    profile=self.language.analyze(query)
    cns["language_profile"]=profile
    cns["communication_policy"]=profile["response_strategy"]
   cns["language_review"]={"state":"LOCAL_PROFILE_PRESENT",
                           "route_override":False,"translation_executed":False,
                           "external_calls":0,"semantic_quality_verified":False}
  except Exception:
   cns["language_review"]={"state":"HOLD_LANGUAGE_REVIEW",
                           "route_override":False,"translation_executed":False,
                           "external_calls":0,"semantic_quality_verified":False}
  return cns

 def answer_feedback(self, typed, audit, entities, *, retain=False, on_demand=None):
  """Prepare held work; production guide intake is separately bounded."""
  import os
  from research_task_admission import research_stopped
  live_guide=callable(on_demand) and typed.get("action")=="GUIDE_SCRIPT" and os.environ.get("VERCEL_ENV")=="production"
  questions=(self.research.answer_gap_questions(typed,audit,entities,guide_full_scope=True)
             if live_guide else self.research.answer_gap_questions(typed,audit,entities))
  report={"state":"NO_EXACT_RESEARCH_SCOPE" if not questions else "REVIEW_PLAN_ONLY",
          "candidate_count":len(questions),"retained_count":0,"busy_count":0,
          "execution_authorized":False,"publication_authorized":False,"external_calls":0}
  if questions and live_guide:
   if research_stopped():
    return {**report,"state":"HOLD_RESEARCH_STOP"}
   return {**report,**on_demand(questions)}
  if not questions or not retain:
   return report
  shared=getattr(self.memory,"_shared",None)
  if (os.environ.get("VERCEL_ENV")!="qa" or shared is None or research_stopped()):
   return {**report,"state":"HOLD_ISOLATED_FEEDBACK_REQUIRED"}
  plans=self.research.plan(questions,max_tasks=len(questions))
  if len(plans)!=len(questions):
   raise ValueError("Incomplete feedback research plan")
  task_ids=set()
  for task in plans:
   tid=task.get("task_id")
   if (not isinstance(tid,str) or not tid or tid in task_ids
       or task.get("review_only") is not True or any(task.get(key) is not False for key in
       ("execution_authorized","source_read_authorized","publication_authorized","curator_approved_for_publication"))):
    raise ValueError("Unsafe or duplicate research feedback task")
   task_ids.add(tid)
  # Validate all handoffs before writing any; individual guards still own
  # concurrent execution and retries. This is not a multi-task transaction.
  for task in plans:
   if research_stopped():
    break
   with shared.catalog_execution_guard(task["task_id"]) as acquired:
    if not acquired:
     report["busy_count"]+=1
     continue
    if research_stopped():
     break
    # Existing memory preserves current revisions on a replay. The held
    # task is visible for review; no authority is granted by the handoff.
    saved=self.memory.remember_task({**task,"status":"WAIT_APPROVED_EXECUTOR"})
    if (saved.get("review_only") is True and saved.get("execution_authorized") is False
            and saved.get("source_read_authorized") is False and saved.get("publication_authorized") is False
            and saved.get("curator_approved_for_publication") is False
            and saved.get("task_id")==task["task_id"]):
     report["retained_count"]+=1
  report["state"]=("HELD_FOR_REVIEW" if report["retained_count"]==len(questions)
                   else "HOLD_FEEDBACK_RECONCILIATION")
  return report

 def finalize_user_answer(self,cns,query,primary,intents,places,result,*,gateway=None,retain_feedback=False,on_demand=None):
  """Use the existing evaluator and exact-scope research handoff together."""
  from cognitive_control import attach
  completed=attach(cns,query,primary,intents,places,result,gateway=gateway,
                feedback=lambda typed,audit,entities:self.answer_feedback(
                    typed,audit,entities,retain=retain_feedback,on_demand=on_demand))
  # Request-local observations are not receipts for the background research
  # executor, durable storage, or independent acceptance.
  from hdvia_process_registry import BRAIN_HANDOFFS
  audit=completed["cognitive_control"]
  feedback=audit.get("research_feedback") or {}
  observed={("synthesis","evaluation"):"REQUEST_REVIEW_OBSERVED"}
  if feedback.get("state") in {"REVIEW_PLAN_ONLY","NO_EXACT_RESEARCH_SCOPE",
                              "HELD_FOR_REVIEW","HOLD_ISOLATED_FEEDBACK_REQUIRED",
                              "HOLD_FEEDBACK_RECONCILIATION","GAP_REVIEW_QUEUED","GAP_REVIEW_ALREADY_QUEUED",
                              "HOLD_GAP_INTAKE_BUSY","HOLD_GAP_QUEUE_LIMIT","HOLD_RESEARCH_STOP","HOLD_GAP_INTAKE_UNAVAILABLE"}:
   observed[("evaluation","research")]="FEEDBACK_REVIEW_OBSERVED"
  elif feedback.get("state")=="HOLD_FEEDBACK_UNAVAILABLE":
   observed[("evaluation","research")]="HOLD_FEEDBACK_UNAVAILABLE"
  try:
   from hdvia_evolution_control import request_improvement_review
   completed["improvement_review"]=request_improvement_review(audit)
   observed[("evaluation","evolution")]="IMPROVEMENT_REVIEW_OBSERVED"
  except Exception:
   completed["improvement_review"]={"mode":"HOLD_IMPROVEMENT_REVIEW_UNAVAILABLE",
      "tasks":[],"execution_authorized":False,"publication_authorized":False,
      "release_authorized":False,"data_acquisition_authorized":False}
   observed[("evaluation","evolution")]="HOLD_IMPROVEMENT_REVIEW_UNAVAILABLE"
  completed["handoff_review"]={
      "scope":"LOCAL_REQUEST_ONLY",
      "contracts":[{"from":a,"to":b,"contract":contract,
                    "observation":observed.get((a,b),"NOT_OBSERVED_IN_REQUEST"),
                    "acceptance":"NOT_VERIFIED"} for a,b,contract in BRAIN_HANDOFFS],
      "runtime_verified":False,"execution_authorized":False,
      "publication_authorized":False,"release_authorized":False}
  return completed

 def _specialists_for(self,cap:Dict[str,Any],ctx:Dict[str,Any],question:str)->list:
  et=str(cap.get("entity_type") or ctx.get("entity_type") or "UNKNOWN")
  q=question.lower()
  out=["EntityContextEngine","EntityCapabilityEngine"]
  if et in {"HISTORICAL_PERSON","HISTORICAL_SITE"} or any(x in q for x in ("lịch sử","di tích","nhân vật","đền thờ")):
   out += ["HistoricalContextEngine","KnowledgeIntelligence","EvidenceEngine"]
  if et in {"FOOD","RESTAURANT"} or any(x in q for x in ("món","ẩm thực","quán","nhà hàng","ăn ở đâu")):
   out += ["RelationshipIntelligenceEngine","KnowledgeIntelligence","LiveData/ServiceStatus","Route/Distance","MediaIntelligence","EvidenceEngine"]
  # Capability availability is not a request. In particular, the weather
  # token may occur in the *not_applicable* profile of a person or dish.
  # Use explicit local question cues, and keep global intent roles advisory.
  from answer_focus import request_phrase
  unavailable=set((cap.get("data_capabilities") or {}).get("not_applicable") or [])
  if ("WEATHER" not in unavailable
      and request_phrase(question,"mưa","thời tiết","weather","dự báo","gió","nhiệt độ")):
   out += ["LiveWeather","Risk/PlanB"]
  if any(x in q for x in ("ở đâu","đi từ","đường","khoảng cách","thời gian đi")):
   out += ["Route/Distance"]
  if any(x in q for x in ("hôm nay","hiện tại","bây giờ","đang mở","đóng cửa")):
   out += ["LiveData/CurrentStatus"]
  out += ["KnowledgeGraph","UnifiedTourismIntelligenceView"]
  return list(dict.fromkeys(out))

 def build_cycle(self,entities:Iterable[Dict[str,Any]],*,existing_questions:Iterable[str]=(),limit_per_entity:int=40,max_tasks:int=100)->Dict[str,Any]:
  # Materialize input once: all specialists must see the same entity and
  # existing-question inventory even when the caller supplies a generator.
  # Copy each row before enrichment; do not mutate the upstream resolver.
  entities=[deepcopy(entity) for entity in entities]
  existing_questions=tuple(existing_questions)
  qs=[]; capability_profiles=[]; context_profiles=[]; temporal_profiles=[]
  for entity in entities:
   name=str(entity.get("entity") or entity.get("name") or "")
   question=str(entity.get("question") or "")
   eid=entity.get("entity_id")
   identity={"entity_id":eid} if isinstance(eid,str) and eid.strip() else {}
   ctx=self.context.classify(name,question,entity.get("entity_type"),description=str(entity.get("description") or ""))
   cap=self.capabilities.classify(name,entity.get("entity_type"),description=str(entity.get("description") or ""))
   context_profiles.append({**ctx,**identity})
   capability_profiles.append({**cap,**identity})
   temporal_profiles.append({**self.temporal.analyze(name,question),**identity})
   qs.extend(self.questions.generate(entity,existing_questions=existing_questions,limit=limit_per_entity))
   qs.extend(self.depth.related_entity_questions(entity))
   entity["capability_profile"]=cap
  skipped_completed = 0
  quality_review=[]
  quality_review_ids=set()
  def skip_completed(task):
   nonlocal skipped_completed
   if self.completion_ledger.is_completed(task):
    skipped_completed += 1
    # Collection completion must not make a missing answer-quality check
    # disappear. Route it to review, not a new unauthorized provider call.
    pending=self.completion_ledger.pending_quality_review(task)
    if pending and pending["completion_id"] not in quality_review_ids and len(quality_review)<max(1,int(max_tasks)):
     quality_review.append(pending)
     quality_review_ids.add(pending["completion_id"])
    return True
   return False
  tasks=self.research.plan(qs,max_tasks=max_tasks,skip_task=skip_completed)
  pending = []
  for t in tasks:
   t["reference_leads"]=list(dict.fromkeys([*t.get("reference_leads", []),
         *self.memory.reference_ids_for_task(t)]))
   pending.append(t)
  ranked=balance_ranked(self.priority.rank([{**t,"freshness_need":1.0 if t["domain"] in OPERATIONAL_DOMAINS else .4,"user_demand":.5,"risk":.3,"change_rate":.4,"geo_relevance":1.0,"source_availability":.7,"gap_severity":.5} for t in pending]))
  self.memory.remember_tasks(ranked[:50])
  return {"ok":True,"version":VERSION,"loop":{"current":"DISCOVER→ENTITY→CAPABILITY→ASK→PLAN→RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH","next":"RESEARCH","continuous":True},"questions":{"generated":len(qs)},"capability_profiles":capability_profiles,"context_profiles":context_profiles,"relationships":self.relationships.infer(context_profiles),"temporal_profiles":temporal_profiles,"research":{"generated":len(tasks)+skipped_completed,"queued":len(ranked),"skipped_completed":skipped_completed,"tasks":ranked,"planning_policy":BALANCED_POLICY},"quality_review":{"pending":quality_review,"count":len(quality_review),"publication_authorized":False,"external_calls":0},"source_review":self.memory.source_review_queue(ranked),"policy":"SOURCE_BACKED_ONLY; UNVERIFIED_CLAIMS_ARE_NOT_PUBLISHED"}
 @staticmethod
 def _eligible_retained_followup(task):
  from knowledge_lifecycle_policy import classify
  scoped_root = (bool(task.get("required_claim_scopes"))
                 and task.get("execution_authorized") is True
                 and task.get("source_read_authorized") is True)
  return not (not task.get("task_id") or (not task.get("parent_task_id") and not scoped_root)
       or (task.get("required_claim_scopes") and
           (task.get("execution_authorized") is not True or task.get("source_read_authorized") is not True))
       or task.get("status")!="QUEUED" or task.get("publication_policy")!="REVIEW_REQUIRED"
       or task.get("curator_approved_for_publication") is True
       or task.get("publication_authorized") is True
       or task.get("review_only") is True or task.get("execution_authorized") is False
       or task.get("source_read_authorized") is False or task.get("national_scope_id")
       or any(str(task.get(key) or "").startswith("national:") for key in ("question_id","parent_question_id"))
       or task.get("review_lane") or task.get("catalog_reference_review")
       or any(str(task.get(key) or "").startswith("HOLD_") for key in ("identity_resolution_status","candidate_status"))
       or classify(task.get("domain"),task.get("question"))["review_interval_hours"] is not None)

 @staticmethod
 def _explicit_candidate_grants(task):
  # A new shared execution lane requires affirmative source/execution
  # approval and an explicit prohibition on publication. Legacy callers
  # retain their existing contracts; this helper never creates a grant.
  return (task.get("execution_authorized") is True
          and task.get("source_read_authorized") is True
          and task.get("publication_authorized") is False
          and task.get("curator_approved_for_publication") is False
          and task.get("publication_policy")=="REVIEW_REQUIRED"
          and task.get("review_only") is not True)

 def retained_followup_batch(self, *, limit, exclude_ids=(), explicit_grants=False, official_fixture_review=False):
  """Bounded shared QA recovery lane for stable, held-publication followups.

  No new source permissions or claims are created. Dynamic tasks and special
  review lanes retain their existing schedulers.
  """
  from datetime import datetime, timezone, timedelta
  from knowledge_lifecycle_policy import classify
  from knowledge_ledger import LedgerUnavailable
  from research_brain import task_identity
  shared=getattr(self.memory,"_shared",None)
  if type(limit) is not int or not 0<=limit<=100 or type(explicit_grants) is not bool:
   raise ValueError("Invalid retained followup limit")
  if type(official_fixture_review) is not bool or (official_fixture_review and not explicit_grants):
   raise ValueError("Invalid official fixture review policy")
  fixtures=None
  if official_fixture_review:
   from official_document_adapter import require_fixture_dispatch, eligible_fixture_task
   fixtures=require_fixture_dispatch(self)
  from research_task_admission import research_stopped
  if shared is None or not limit or research_stopped():
   return []
  self.memory.refresh()
  excluded=set(exclude_ids)
  eligible=[]
  for task in self.memory.data.get("tasks",{}).values():
   tid=task.get("task_id")
   eligible_task=(self._eligible_retained_followup({**task,"review_lane":False})
                  and eligible_fixture_task(task,fixtures)) if official_fixture_review else self._eligible_retained_followup(task)
   if tid in excluded or not eligible_task:
    continue
   if explicit_grants and not self._explicit_candidate_grants(task):
    continue
   if tid!=task_identity(task):
    raise LedgerUnavailable("Retained task identity mismatch")
   eligible.append(task)
  keys={task["task_id"]:"completion:"+self.completion_ledger._completion_id(task) for task in eligible}
  checkpoints=shared.current_many(keys.values())
  attempt_keys={task["task_id"]:self.completion_ledger.attempt_key(task) for task in eligible}
  attempts=shared.current_many(attempt_keys.values())
  now=datetime.now(timezone.utc)
  pending=[]
  for task in eligible:
   key=keys[task["task_id"]]
   checkpoint=checkpoints.get(key)
   stamp=""
   if checkpoint:
    row=checkpoint["payload"]
    if (row.get("completion_id")!=key.removeprefix("completion:")
        or row.get("status") not in {"OPEN","COMPLETED"}
        or not isinstance(row.get("state_fingerprint"),str)):
     raise LedgerUnavailable("Invalid retained completion state")
    if row.get("status")=="COMPLETED" and row.get("decision")=="DONE":
     continue
    stamp=row.get("observed_at")
    try:
     observed=datetime.fromisoformat(stamp.replace("Z","+00:00"))
     if observed.tzinfo is None:
      raise ValueError("Missing time zone")
    except (AttributeError,ValueError):
     raise LedgerUnavailable("Invalid retained completion time") from None
    # Bound repeat attempts on unresolved work; unattempted tasks go first.
    if observed>now-timedelta(hours=1):
     continue
   attempt_key=attempt_keys[task["task_id"]]
   attempted=self.completion_ledger.attempt_time(attempts.get(attempt_key),attempt_key)
   if attempted and attempted>now-timedelta(hours=1):
    continue
   last_attempt=attempted.isoformat() if attempted else ""
   pending.append((bool(checkpoint or attempted),max(stamp,last_attempt),task.get("created_at") or "",task["task_id"],task))
  pending.sort(key=lambda row:row[:4])
  return [{**row[4],"_retained_recovery":True} for row in pending[:limit]]

 def execute_research_cycle(self,cycle:Dict[str,Any],*,max_tasks:int=12,source_limit:int=5,generate_followups:bool=True,followup_task_limit:int=100,require_explicit_grants:bool=False,max_pending_dispatches:int=100,official_fixture_review:bool=False)->Dict[str,Any]:
  from research_task_admission import (admission, local_execution_guard, validate_cycle_limits,
                                       research_stopped, validate_dispatch_limit, shared_dispatch_pressure)
  execution_cap, scan_cap=validate_cycle_limits(max_tasks,source_limit,followup_task_limit)
  validate_dispatch_limit(max_pending_dispatches)
  if type(require_explicit_grants) is not bool:
   raise ValueError("Invalid explicit grant policy")
  if type(official_fixture_review) is not bool or (official_fixture_review and not require_explicit_grants):
   raise ValueError("Invalid official fixture review policy")
  fixtures=None
  if official_fixture_review:
   from official_document_adapter import require_fixture_dispatch, eligible_fixture_task
   fixtures=require_fixture_dispatch(self)
  # Held/completed/busy tasks must not consume the execution quota. Keep
  # scanning bounded independently so a long blocked queue cannot stall
  # eligible research or create unlimited ledger reads.
  tasks=[]; collected=[]; remembered=verified=candidates=promoted=0; followup_tasks=[]; sync_events=0; skipped_completed=0; evidence_records_written=0; new_references=0; skipped_held=0; skipped_busy=0; skipped_cooldown=0
  shared=getattr(self.memory, "_shared", None)
  durable_followups={}
  pressure={"state":"NOT_APPLICABLE_LOCAL" if shared is None else "NOT_CHECKED",
            "high_water":max_pending_dispatches,"checks":0,"replay_attempted":False,
            "processed":0,"pending_at_least":0,"deferred_new_starts":False,
            "additional_external_calls":0,"publication_authorized":False}
  admitted,skipped_duplicate,held_conflict=admission((cycle.get("research") or {}).get("tasks") or [],scan_cap)
  stopped=False
  for task in admitted:
   if research_stopped():
    stopped=True
    break
   if len(collected)>=execution_cap:
    break
   tasks.append(task)
   # A recovered shared revision must never fall back to a local file
   # executor if the configured shared checkpoint store is unavailable.
   if require_explicit_grants and (shared is None or task.get("_retained_recovery") is not True
                                   or not self._explicit_candidate_grants(task)):
    skipped_held += 1
    continue
   if task.get("_retained_recovery") is True and shared is None:
    skipped_held += 1
    continue
   # Explicit holds apply to every lane, not only national inventory.
   # Missing flags retain legacy behavior; national scopes require both grants.
   if (task.get("required_claim_scopes") and
       (task.get("execution_authorized") is not True or task.get("source_read_authorized") is not True)):
    skipped_held += 1
    continue
   if (task.get("review_only") is True or task.get("execution_authorized") is False
       or task.get("source_read_authorized") is False
       or ((str(task.get("question_id") or "").startswith("national:") or task.get("national_scope_id")) and
           (task.get("execution_authorized") is not True or task.get("source_read_authorized") is not True))):
    skipped_held += 1
    continue
   from research_brain import task_identity
   execution_id=task.get("task_id") or task_identity(task)
   guard=shared.catalog_execution_guard(execution_id) if shared is not None else local_execution_guard(self.runtime_root,execution_id)
   with guard as acquired:
    if research_stopped():
     stopped=True
     break
    if not acquired:
     skipped_busy += 1
     continue
    if shared is not None:
     from knowledge_ledger import LedgerUnavailable
     tid=task.get("task_id") or task_identity(task)
     checkpoint=shared.current(self.memory._task_key(tid))
     if checkpoint is not None:
      prior=self.memory._task_from_checkpoint(checkpoint)
      # A queued/replayed input cannot bypass the current retained review hold.
      from research_brain import CLAIM_QUALIFIER_FIELDS
      identity=("entity_id","candidate_id","domain","question","question_id","topic_id","related_entity_id","parent_task_id","national_scope_id","required_claim_scopes",*CLAIM_QUALIFIER_FIELDS)
      if any(task.get(field)!=prior.get(field) for field in identity):
       raise LedgerUnavailable("Conflicting retained research task scope")
      if (prior.get("review_only") is True
          or prior.get("execution_authorized") is False or prior.get("source_read_authorized") is False
          or any(task.get(field) is True and prior.get(field) is not True for field in
                 ("execution_authorized","source_read_authorized","curator_approved_for_publication","publication_authorized"))
          or (prior.get("publication_policy")=="REVIEW_REQUIRED" and task.get("publication_policy")!="REVIEW_REQUIRED")):
       skipped_held += 1
       continue
     if task.get("_retained_recovery") is True:
      # A recovered selection is only valid for the exact retained revision.
      # Never execute a stale, missing or modified task from another worker.
      if (checkpoint is None or task.get("_shared_task_revision")!=prior.get("_shared_task_revision")
          or not ((self._eligible_retained_followup({**prior,"review_lane":False})
                   and eligible_fixture_task(prior,fixtures)) if official_fixture_review
                  else self._eligible_retained_followup(prior))
          or (require_explicit_grants and not self._explicit_candidate_grants(prior))):
       skipped_held += 1
       continue
      task={**prior,"_retained_recovery":True}
    completion = self.completion_ledger.get(task)
    if self.completion_ledger.is_completed(task):
     skipped_completed += 1
     continue
    if shared is not None and task.get("_retained_recovery") is True:
     # Selection and execution can be separated by a different worker's
     # unresolved outcome, including older records without attempt tracking.
     from datetime import datetime,timezone,timedelta
     outcome=completion
     if outcome is not None:
      try:
       observed=datetime.fromisoformat(outcome["observed_at"].replace("Z","+00:00"))
       if observed.tzinfo is None:
        raise ValueError("Missing time zone")
      except (KeyError,AttributeError,ValueError):
       raise LedgerUnavailable("Invalid retained completion time") from None
      if observed>datetime.now(timezone.utc)-timedelta(hours=1):
       skipped_cooldown += 1
       continue
    # The downstream journal is checked before an attempt is recorded or a
    # provider called. No global task lock: unrelated work can still proceed
    # below high water. A saturated batch drains at most once per cycle.
    if shared is not None:
     probe=shared_dispatch_pressure(shared,self.knowledge_sync,limit=max_pending_dispatches,
                                    replay_allowed=not pressure["replay_attempted"])
     pressure.update(state=probe["state"],pending_at_least=probe["pending_at_least"],
                     checks=pressure["checks"]+1,
                     replay_attempted=pressure["replay_attempted"] or probe["replayed"],
                     processed=pressure["processed"]+probe["processed"])
     if probe.get("replay_metrics") is not None:
      pressure["replay_metrics"]=probe["replay_metrics"]
     if research_stopped():
      stopped=True
      break
     if probe["state"]=="DEFER_PENDING_DISPATCH":
      pressure["deferred_new_starts"]=True
      break
    supervised_catalog = bool(task.get("review_lane") is True and task.get("recognition_gap_key")
                              and task.get("review_source_allowlist")==["wikipedia"])
    if shared is not None and (task.get("parent_task_id") or task.get("required_claim_scopes") or supervised_catalog) and task.get("publication_policy")=="REVIEW_REQUIRED":
     from qa.evolution_safety import MAX_ATTEMPTS
     if not self.completion_ledger.begin_shared_attempt(
         task, enforce_cooldown=task.get("_retained_recovery") is True or supervised_catalog,
         max_attempts=MAX_ATTEMPTS if supervised_catalog else None):
      skipped_cooldown += 1
      continue
    from adaptive_research_policy import failed_source_families, source_families
    if not task.get("review_lane") and not task.get("catalog_reference_review"):
     failed = source_families((completion or {}).get("adaptive_failed_families"),
                              task.get("adaptive_failed_families"))
     if failed:
      task["adaptive_failed_families"] = failed
    # Refresh retained ordinary planning advice only after the durable
    # identity, permission and cooldown checks above. Do not modify the
    # checkpoint or widen any supervised/explicit source contract.
    if task.get("_retained_recovery") is True:
     from research_brain import refresh_research_advisory
     task=refresh_research_advisory(task)
    cap=self.capabilities.plan(str(task.get("entity") or ""), str(task.get("question") or ""), task.get("entity_type"), description=str(task.get("description") or "")); task["context_profile"]=self.context.classify(str(task.get("entity") or ""), str(task.get("question") or ""), task.get("entity_type"), description=str(task.get("description") or "")); task["temporal_profile"]=self.temporal.analyze(str(task.get("entity") or ""), str(task.get("question") or "")); task["capability_plan"]=cap
    result=run_internet_pipeline(task,self.collector,self.validation,self.evidence,self.promoter,self.events,self.knowledge_sync,source_limit=source_limit)
    discovery=(result.get("source_discovery") or {}).get("references", [])
    if discovery:
     saved=self.memory.remember_source_references(discovery, task=task)
     new_references+=saved["new"]
    review=result.get("reference_review")
    if isinstance(review,dict):
     result["reference_receipt"]=self.memory.remember_reference_review(task,review)
    evidence=result.get("evidence") or {}
    promotion=result.get("promotion") or {}
    fetch = result.get("fetch") or {}
    if not task.get("review_lane") and not task.get("catalog_reference_review"):
     failed = source_families(task.get("adaptive_failed_families"),
                              failed_source_families(fetch.get("sources") or []))
     if failed:
      evidence["adaptive_failed_families"] = failed
    held_for_review = promotion.get("reason") == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
    learning_evidence = ({**evidence, "status":"CANDIDATE_REVIEW"} if held_for_review else evidence)
    observations = fetch.get("observations") or []
    status = learning_evidence.get("status", "CANDIDATE")
    observation_statuses = {}
    if status in {"VERIFIED", "CANDIDATE_REVIEW"}:
     supporting = {id(row) for row in evidence.get("evidence") or []}
     observation_statuses.update({id(row): "CANDIDATE" for row in observations if id(row) not in supporting})
    observation_statuses.update({id(row["observation"]): row["reason"]
                                 for row in fetch.get("rejected_observations") or []})
    evidence_ledger_result = self.evidence_ledger.record(
     task, observations, status=status, observation_statuses=observation_statuses
    )
    evidence_records_written += evidence_ledger_result.get("written", 0)
    # Route retained publisher fields into the separate candidate ledger,
    # not into observations used to verify or publish the answer.
    if (result.get("official_authority_review") or {}).get("retained_candidate_metadata_count",0):
     from official_authority_review import retain_scoped_candidate_evidence
     metadata_ids=retain_scoped_candidate_evidence(task,self.evidence_ledger)
     if metadata_ids:
      result["official_metadata_evidence_ids"]=metadata_ids
    if evidence.get("selected"):
     sel=evidence["selected"]; fs=learning_evidence.get("status","CANDIDATE"); self.memory.remember_claim(task.get("entity_id") or task.get("candidate_id") or task.get("entity") or "unknown",task.get("question") or "",sel.get("value"),source=sel.get("source","unknown"),confidence=evidence.get("confidence",0),status=fs); remembered+=1; verified+=int(fs=="VERIFIED"); candidates+=int(fs!="VERIFIED")
    promoted+=int(promotion.get("promoted",False)); sync_events+=len(result.get("events") or [])
    followups=self.adaptive.followups(task,learning_evidence) if generate_followups else []
    if followups and task.get("catalog_reference_review"):
     for question in self.depth.questions(task, limit=13):
      if question["domain"] == task["domain"] and question["question"] != task["question"]:
       from research_brain import FOLLOWUP_FIELDS
       lineage={key:followups[0][key] for key in FOLLOWUP_FIELDS if key in followups[0] and key!="reason"}
       followups = [*followups[:2],{**question,**lineage,"parent_task_id":task["task_id"],
                    "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}]
       break
    # Directly exercise the real downstream consumer after a committed
    # publication; a dispatch count alone is not evidence of selection.
    checker=getattr(self.knowledge_sync,"confirm_research_consumption",None)
    if callable(checker) and (promotion.get("promoted") is True or promotion.get("reason")=="ALREADY_CURRENT"):
     result["consumer_check"]=checker(task,promotion,result.get("sync") or {})
    evaluation=self.evaluator.evaluate(task,learning_evidence,followups,pipeline=result)
    if require_explicit_grants:
     # A new question has not been individually authorized. Keep all four
     # permissions explicitly false, including at the retained child boundary.
     followups=[{**child,"review_only":True,"execution_authorized":False,
                 "source_read_authorized":False,"publication_authorized":False,
                 "curator_approved_for_publication":False,"publication_policy":"REVIEW_REQUIRED"}
                for child in followups]
    followup_tasks.extend(followups)
    memory_receipt=self.learning_memory.remember(task,evaluation,{"source_count":evidence.get("independent_sources",0),"source_families":evidence.get("source_families",0),"status":learning_evidence.get("status"),"evidence_grade":learning_evidence.get("evidence_grade"),"adaptive_action":evaluation.get("adaptive_action")})
    if require_explicit_grants:
     retained=self.learning_memory.get_shared(task,evaluation)
     if not retained or retained.get("memory_id")!=memory_receipt.get("memory_id"):
      raise LedgerUnavailable("Learning decision handoff not confirmed")
    if followups:
     # Persist every bounded child before acknowledging the parent in BOTH
     # storage modes. The return cap limits handoff, not durable retention.
     planned=self.research.plan(followups,max_tasks=len(followups))
     for child in planned:
      child["reference_leads"]=list(dict.fromkeys([*child.get("reference_leads",[]),
            *self.memory.reference_ids_for_task(child)]))
     from research_task_admission import confirmed_followups
     saved=confirmed_followups(planned,self.memory.remember_tasks(planned))
     if require_explicit_grants:
      for child in saved:
       checkpoint=shared.current(self.memory._task_key(child["task_id"]))
       retained=self.memory._task_from_checkpoint(checkpoint) if checkpoint else None
       if (not retained or retained.get("_shared_task_revision")!=child.get("_shared_task_revision")
           or retained.get("review_only") is not True
           or retained.get("publication_policy")!="REVIEW_REQUIRED"
           or any(retained.get(k) is not False for k in ("execution_authorized",
                    "source_read_authorized","publication_authorized","curator_approved_for_publication"))):
        raise LedgerUnavailable("Held learning child handoff not confirmed")
     for child in saved:
      durable_followups.setdefault(child["task_id"],child)
    self.completion_ledger.mark(task,evaluation,learning_evidence)
    collected.append({"task_id":task.get("task_id"),"entity":task.get("entity"),"question":task.get("question"),"internet_pipeline":result,"evaluation":evaluation,"evidence_ledger":evidence_ledger_result})
  next_tasks=list(durable_followups.values())[:max(1,int(followup_task_limit))]
  return {"ok":True,"version":VERSION,"stopped":stopped or research_stopped(),"executed_tasks":len(collected),"skipped_completed_tasks":skipped_completed,"skipped_held_tasks":skipped_held,"skipped_busy_tasks":skipped_busy,"skipped_cooldown_tasks":skipped_cooldown,"skipped_duplicate_tasks":skipped_duplicate,"held_conflicting_task_ids":held_conflict,"dispatch_backpressure":pressure,"collected":collected,"remembered_claims":remembered,"verified_claims":verified,"candidate_claims":candidates,"promoted_claims":promoted,"followup_questions":len(followup_tasks),"next_research_tasks":len(next_tasks),"durably_queued_followups":len(durable_followups),"next_tasks":next_tasks,"knowledge_sync_events":sync_events,"evidence_records_written":evidence_records_written,"source_review":self.memory.source_review_queue(tasks),"source_discovery":{"new_references":new_references,"stored_references":len(self.memory.data.get("source_references", {})),"additional_external_calls":0,"publication_authorized":False},"loop_state":"RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH→RESEARCH","internet_acquisition":"2.4.1_HARDENED"}

 def health(self,records=None):
  # Construction and a score do not establish runtime health. Keep legacy
  # brain keys for readers, but report lack of observations explicitly.
  names=("entity","capability","applicability","question","research","validation",
         "memory","gap","priority","media","geo","source_registry","evidence",
         "verification_policy","knowledge_sync","research_memory",
         "source_auto_discovery","source_expansion","knowledge_sync_engine")
  return {"ok":True,"version":VERSION,"brains":dict.fromkeys(names,"NOT_OBSERVED"),
          "runtime_verified":False,"knowledge_health":self.health_engine.score(records or [])}
