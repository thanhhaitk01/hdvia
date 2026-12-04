"""HDVIA Beta 2.2 Unified Autonomous Intelligence Orchestrator."""
from __future__ import annotations
from typing import Any,Dict,Iterable
from pathlib import Path
from question_brain import QuestionBrain
from research_brain import ResearchBrain
from validation_brain import ValidationBrain
from memory_brain import MemoryBrain
from knowledge_gap_engine import KnowledgeGapEngine
from learning_priority_engine import LearningPriorityEngine
from knowledge_health import KnowledgeHealth
from source_registry import status as source_registry_status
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
from language_interaction_engine import LanguageInteractionEngine
from development_brain import DevelopmentBrain
VERSION="2.4.2"
class IntelligenceOrchestrator:
 VERSION=VERSION
 def __init__(self,root):
  self.root=Path(root)
  self.questions=QuestionBrain(); self.research=ResearchBrain(); self.validation=ValidationBrain(); self.memory=MemoryBrain(root); self.gaps=KnowledgeGapEngine(); self.priority=LearningPriorityEngine(); self.health_engine=KnowledgeHealth(); self.collector=SourceResearchEngine(); self.evidence=EvidenceEngine(); self.adaptive=AdaptiveResearchEngine(); self.promoter=KnowledgePromotionEngine(root); self.evaluator=ResearchResultEvaluator(); self.events=KnowledgeEventBus(root); self.learning_memory=AutonomousLearningMemory(root); self.completion_ledger=ResearchCompletionLedger(root); self.source_discovery=SourceAutoDiscoveryEngine(self.collector); self.knowledge_sync=KnowledgeSyncEngine(root); self.capabilities=EntityCapabilityEngine(); self.applicability=DataApplicabilityEngine(); self.source_expansion=SourceExpansionEngine(__import__("source_registry",fromlist=["SOURCES"]).SOURCES,self.collector.connector_manager); self.context=EntityContextEngine(); self.relationships=RelationshipIntelligenceEngine(); self.temporal=TemporalEntityEngine(); self.historical=HistoricalContextEngine(); self.journey24=JourneyIntelligence24(); self.depth=KnowledgeDepthEngine(); self.language=LanguageInteractionEngine(); self.development=DevelopmentBrain()
 def plan_user_query(self,query:str,entities:Iterable[Dict[str,Any]]=())->Dict[str,Any]:
  """Pure query-routing contract: every user query passes the CNS before specialist engines.
  This method does not persist memory, collect external data, or mutate knowledge.
  """
  q=" ".join(str(query or "").strip().split())
  language_profile=self.language.analyze(q)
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
   context.append(ctx); capabilities.append(cap); temporal.append(tmp)
   dispatch.append({"entity":name,"entity_type":cap.get("entity_type") or ctx.get("entity_type"),"specialists":self._specialists_for(cap,ctx,question)})
  relationships=self.relationships.infer(context)
  return {"version":VERSION,"query":q,"stage":"DISCOVER→ENTITY→CONTEXT→CAPABILITY→ROUTING","context_profiles":context,"capability_plans":capabilities,"temporal_profiles":temporal,"relationships":relationships,"specialist_dispatch":dispatch,"language_profile":language_profile,"communication_policy":language_profile.get("response_strategy",{}),"mandatory":True}

 def _specialists_for(self,cap:Dict[str,Any],ctx:Dict[str,Any],question:str)->list:
  et=str(cap.get("entity_type") or ctx.get("entity_type") or "UNKNOWN")
  q=question.lower()
  out=["EntityContextEngine","EntityCapabilityEngine"]
  if et in {"HISTORICAL_PERSON","HISTORICAL_SITE"} or any(x in q for x in ("lịch sử","di tích","nhân vật","đền thờ")):
   out += ["HistoricalContextEngine","KnowledgeIntelligence","EvidenceEngine"]
  if et in {"FOOD","RESTAURANT"} or any(x in q for x in ("món","ẩm thực","quán","nhà hàng","ăn ở đâu")):
   out += ["RelationshipIntelligenceEngine","KnowledgeIntelligence","LiveData/ServiceStatus","Route/Distance","MediaIntelligence","EvidenceEngine"]
  if "WEATHER" in str(cap) or any(x in q for x in ("mưa","thời tiết","dự báo","gió","nhiệt độ")):
   out += ["LiveWeather","Risk/PlanB"]
  if any(x in q for x in ("ở đâu","đi từ","đường","khoảng cách","thời gian đi")):
   out += ["Route/Distance"]
  if any(x in q for x in ("hôm nay","hiện tại","bây giờ","đang mở","đóng cửa")):
   out += ["LiveData/CurrentStatus"]
  out += ["KnowledgeGraph","UnifiedTourismIntelligenceView"]
  return list(dict.fromkeys(out))

 def build_cycle(self,entities:Iterable[Dict[str,Any]],*,existing_questions:Iterable[str]=(),limit_per_entity:int=40,max_tasks:int=100)->Dict[str,Any]:
  qs=[]; capability_profiles=[]; context_profiles=[]
  for entity in entities:
   name=str(entity.get("entity") or entity.get("name") or "")
   ctx=self.context.classify(name, str(entity.get("question") or ""), entity.get("entity_type"), description=str(entity.get("description") or "")); context_profiles.append(ctx)
   cap=self.capabilities.classify(name, entity.get("entity_type"), description=str(entity.get("description") or "")); capability_profiles.append(cap)
   qs.extend(self.questions.generate(entity,existing_questions=existing_questions,limit=limit_per_entity))
   qs.extend(self.depth.related_entity_questions(entity))
   entity["capability_profile"]=cap
  tasks=self.research.plan(qs,max_tasks=max_tasks)
  skipped_completed = 0
  pending = []
  for t in tasks:
   if self.completion_ledger.is_completed(t):
    skipped_completed += 1
    continue
   pending.append(t)
  ranked=self.priority.rank([{**t,"freshness_need":1.0 if t["domain"] in {"WEATHER","CURRENT","ROUTE","SAFETY"} else .4,"user_demand":.5,"risk":.3,"change_rate":.4,"geo_relevance":1.0,"source_availability":.7,"gap_severity":.5} for t in pending])
  for t in ranked:self.memory.remember_task(t)
  return {"ok":True,"version":VERSION,"loop":{"current":"DISCOVER→ENTITY→CAPABILITY→ASK→PLAN→RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH","next":"RESEARCH","continuous":True},"questions":{"generated":len(qs)},"capability_profiles":capability_profiles,"context_profiles":context_profiles,"relationships":self.relationships.infer(context_profiles),"temporal_profiles":[self.temporal.analyze(str(e.get("entity") or e.get("name") or ""), str(e.get("question") or "")) for e in entities],"research":{"generated":len(tasks),"queued":len(ranked),"skipped_completed":skipped_completed,"tasks":ranked},"policy":"SOURCE_BACKED_ONLY; UNVERIFIED_CLAIMS_ARE_NOT_PUBLISHED","source_registry":source_registry_status(),"source_discovery":self.source_discovery.discover(),"source_expansion":self.source_expansion.plan()}
 def execute_research_cycle(self,cycle:Dict[str,Any],*,max_tasks:int=12,source_limit:int=5,research_rounds:int=3,max_followups_per_round:int=2)->Dict[str,Any]:
  """Execute bounded research rounds, including adaptive follow-ups in the same cycle.
  Round 1 researches the planned tasks; later rounds execute only the follow-ups
  generated from the prior round, preserving source exclusions end-to-end.
  """
  task_cap=max(1,int(max_tasks))
  remaining=task_cap
  queue=list((cycle.get("research") or {}).get("tasks") or [])[:task_cap]
  collected=[]; remembered=verified=candidates=promoted=0; followup_tasks=[]; sync_events=0; skipped_completed=0; rounds_executed=0; observations_by_task={}; tasks_by_id={}; claim_status_by_root={}
  for round_no in range(max(1,int(research_rounds))):
   if not queue or remaining <= 0: break
   current=queue[:remaining]; queue=[]
   rounds_executed += 1
   round_followups=[]
   for task in current:
    if self.completion_ledger.is_completed(task):
     skipped_completed += 1
     continue
    cap=self.capabilities.plan(str(task.get("entity") or ""), str(task.get("question") or ""), task.get("entity_type"), description=str(task.get("description") or ""))
    task["context_profile"]=self.context.classify(str(task.get("entity") or ""), str(task.get("question") or ""), task.get("entity_type"), description=str(task.get("description") or ""))
    task["temporal_profile"]=self.temporal.analyze(str(task.get("entity") or ""), str(task.get("question") or ""))
    task["capability_plan"]=cap
    result=run_internet_pipeline(task,self.collector,self.validation,self.evidence,self.promoter,self.events,self.knowledge_sync,source_limit=source_limit)
    evidence=result.get("evidence") or {}; promotion=result.get("promotion") or {}
    # Adaptive follow-ups must add evidence to the parent claim, not start a
    # disconnected claim-validation universe. Re-fuse parent + new observations
    # before deciding whether the follow-up created new verification value.
    tasks_by_id[task.get("task_id")]=task
    parent_id=task.get("parent_task_id")
    # Count each root research claim once even when adaptive follow-up rounds
    # re-evaluate it. The latest fused evidence state replaces the earlier one.
    root_task_id=task.get("task_id")
    ancestor_id=parent_id
    while ancestor_id and ancestor_id in tasks_by_id:
     root_task_id=ancestor_id
     ancestor_id=tasks_by_id[ancestor_id].get("parent_task_id")
    current_observations=(result.get("fetch") or {}).get("observations") or []
    if parent_id and parent_id in observations_by_task:
     # Follow-up questions intentionally add a validation suffix, so their
     # claim_key is different from the parent by design. For evidence fusion,
     # bind every follow-up observation back to the parent claim key while
     # retaining the original follow-up question for provenance.
     parent_observations=observations_by_task[parent_id]
     parent_claim_key=next(
      (str(obs.get("claim_key") or "").strip() for obs in parent_observations if str(obs.get("claim_key") or "").strip()),
      f"{task.get('entity','')}|{tasks_by_id.get(parent_id,{}).get('question',task.get('question',''))}",
     )
     # EvidenceEngine expands atomic claims and groups them by atomic claim_key.
     # Binding only the observation envelope is therefore insufficient: a
     # follow-up "name" claim must reuse the parent's "name" claim key, while
     # preserving its original follow-up key for provenance.
     parent_atomic_keys={}
     for parent_observation in parent_observations:
      for atomic in (parent_observation.get("atomic_claims") or []):
       if not isinstance(atomic,dict):
        continue
       field=str(atomic.get("claim_field") or "").strip().lower()
       claim_key=str(atomic.get("claim_key") or "").strip()
       if field and claim_key and field not in parent_atomic_keys:
        parent_atomic_keys[field]=claim_key
     bound_followup_observations=[]
     for observation in current_observations:
      bound=dict(observation)
      bound["followup_claim_key"]=bound.get("claim_key")
      atomic_claims=[]
      for atomic in (observation.get("atomic_claims") or []):
       if not isinstance(atomic,dict):
        continue
       normalized_atomic=dict(atomic)
       field=str(normalized_atomic.get("claim_field") or "").strip().lower()
       normalized_atomic["followup_claim_key"]=normalized_atomic.get("claim_key")
       # Only fuse a follow-up atomic claim with the parent when both represent
       # the same factual field. Unmatched fields (e.g. coordinates when the
       # parent only established a name) must keep their own claim key; forcing
       # them into one envelope creates artificial conflicts between unrelated
       # facts and prevents multi-source verification.
       normalized_atomic["claim_key"]=parent_atomic_keys.get(field, normalized_atomic.get("claim_key"))
       atomic_claims.append(normalized_atomic)
      if atomic_claims:
       bound["atomic_claims"]=atomic_claims
      bound["claim_key"]=parent_claim_key
      bound_followup_observations.append(bound)
     merged_observations=parent_observations+bound_followup_observations
     evidence=self.evidence.assess(merged_observations,task.get("domain","GENERAL"))
     result["evidence"]=evidence
     if evidence.get("selected") and evidence.get("status")=="VERIFIED" and not promotion.get("promoted"):
      promotion=self.promoter.promote(tasks_by_id.get(parent_id,task),evidence)
      result["promotion"]=promotion
     result["state"]=evidence.get("status","CANDIDATE")
    observations_by_task[task.get("task_id")]=((observations_by_task.get(parent_id) or [])+current_observations) if parent_id else current_observations
    if evidence.get("selected"):
     sel=evidence["selected"]; fs=evidence.get("status","CANDIDATE")
     self.memory.remember_claim(task.get("entity_id") or task.get("entity") or "unknown",task.get("question") or "",sel.get("value"),source=sel.get("source","unknown"),confidence=evidence.get("confidence",0),status=fs)
     remembered+=1
     claim_status_by_root[root_task_id]=fs
    promoted+=int(promotion.get("promoted",False)); sync_events+=len(result.get("events") or [])
    followups=self.adaptive.followups(task,evidence); evaluation=self.evaluator.evaluate(task,evidence,followups)
    round_followups.extend(followups)
    self.learning_memory.remember(task,evaluation,{"source_count":evidence.get("independent_sources",0),"source_families":evidence.get("source_families",0),"status":evidence.get("status")})
    self.completion_ledger.mark(task,evaluation,evidence)
    collected.append({"task_id":task.get("task_id"),"entity":task.get("entity"),"question":task.get("question"),"research_round":round_no+1,"internet_pipeline":result,"evaluation":evaluation})
    remaining -= 1
   followup_tasks.extend(round_followups)
   if round_followups:
    # Preserve the final bounded round's follow-ups for the next scheduled cycle.
    # Previously queue was cleared at the start of each round, so follow-ups
    # generated in the last round were silently discarded from next_tasks.
    followup_cap=max(1,int(max_followups_per_round))
    queue=self.research.plan(round_followups,max_tasks=max(1,min(followup_cap,len(round_followups))))
    for t in queue:self.memory.remember_task(t)
    # Keep adaptive follow-ups for the next scheduled cycle when this cycle's
    # total execution budget is exhausted; max_tasks is a hard total cap,
    # not a per-round allowance.
    if remaining <= 0:
     break
  next_tasks=queue
  verified=sum(1 for status in claim_status_by_root.values() if status=="VERIFIED")
  candidates=sum(1 for status in claim_status_by_root.values() if status!="VERIFIED")
  return {"ok":True,"version":VERSION,"executed_tasks":len(collected),"research_rounds_executed":rounds_executed,"skipped_completed_tasks":skipped_completed,"collected":collected,"remembered_claims":remembered,"verified_claims":verified,"candidate_claims":candidates,"promoted_claims":promoted,"followup_questions":len(followup_tasks),"followup_execution_cap":max(1,int(max_followups_per_round)),"next_research_tasks":len(next_tasks),"next_tasks":next_tasks,"knowledge_sync_events":sync_events,"loop_state":"RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH→RESEARCH","internet_acquisition":"2.4.1_HARDENED"}

 def _load_verified_knowledge(self):
  """Load only canonical VERIFIED records; research memory is not published truth."""
  path=self.root/"data"/"warehouse"/"validated_knowledge.jsonl"
  rows=[]
  if not path.exists():
   return rows
  try:
   with path.open("r",encoding="utf-8") as stream:
    for line in stream:
     if not line.strip():
      continue
     try:
      row=__import__("json").loads(line)
     except (ValueError,TypeError):
      continue
     if isinstance(row,dict) and str(row.get("status","")).upper()=="VERIFIED":
      rows.append(row)
  except OSError:
   return []
  return rows

 def health(self,records=None):
  source_records=records if records is not None else self._load_verified_knowledge()
  result=self.health_engine.score(source_records)
  result["source"]="provided" if records is not None else "validated_knowledge.jsonl"
  result["warehouse_file_exists"]=(self.root/"data"/"warehouse"/"validated_knowledge.jsonl").exists()
  return {"ok":True,"version":VERSION,"brains":{"entity":"READY","capability":"READY","applicability":"READY","question":"READY","research":"READY","validation":"READY","memory":"READY","gap":"READY","priority":"READY","media":"READY","geo":"READY","source_registry":"READY","evidence":"READY","verification_policy":"READY","knowledge_sync":"READY","research_memory":"READY","source_auto_discovery":"READY","source_expansion":"READY","knowledge_sync_engine":"READY","language_interaction":"READY","development_brain":"READY"},"knowledge_health":result}
