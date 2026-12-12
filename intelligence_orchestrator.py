"""HDVIA Beta 2.2 Unified Autonomous Intelligence Orchestrator."""
from __future__ import annotations
from typing import Any,Dict,Iterable
from question_brain import QuestionBrain
from research_brain import ResearchBrain
from validation_brain import ValidationBrain
from memory_brain import MemoryBrain
from knowledge_gap_engine import KnowledgeGapEngine
from learning_priority_engine import LearningPriorityEngine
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
VERSION="2.4.2"
class IntelligenceOrchestrator:
 VERSION=VERSION
 def __init__(self,root):
  self.questions=QuestionBrain(); self.research=ResearchBrain(); self.validation=ValidationBrain(); self.memory=MemoryBrain(root); self.gaps=KnowledgeGapEngine(); self.priority=LearningPriorityEngine(); self.health_engine=KnowledgeHealth(); self.collector=SourceResearchEngine(); self.evidence=EvidenceEngine(); self.adaptive=AdaptiveResearchEngine(); self.promoter=KnowledgePromotionEngine(root); self.evaluator=ResearchResultEvaluator(); self.events=KnowledgeEventBus(root); self.learning_memory=AutonomousLearningMemory(root); self.completion_ledger=ResearchCompletionLedger(root); self.source_discovery=SourceAutoDiscoveryEngine(self.collector); self.knowledge_sync=KnowledgeSyncEngine(root); self.capabilities=EntityCapabilityEngine(); self.applicability=DataApplicabilityEngine(); self.source_expansion=SourceExpansionEngine(__import__("source_registry",fromlist=["SOURCES"]).SOURCES,self.collector.connector_manager); self.context=EntityContextEngine(); self.relationships=RelationshipIntelligenceEngine(); self.temporal=TemporalEntityEngine(); self.historical=HistoricalContextEngine(); self.journey24=JourneyIntelligence24(); self.depth=KnowledgeDepthEngine(); self.evidence_ledger=ResearchEvidenceLedger(root)
 def plan_user_query(self,query:str,entities:Iterable[Dict[str,Any]]=())->Dict[str,Any]:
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
   context.append(ctx); capabilities.append(cap); temporal.append(tmp)
   dispatch.append({"entity":name,"entity_type":cap.get("entity_type") or ctx.get("entity_type"),"specialists":self._specialists_for(cap,ctx,question)})
  relationships=self.relationships.infer(context)
  result={"version":VERSION,"query":q,"stage":"DISCOVER→ENTITY→CONTEXT→CAPABILITY→ROUTING","context_profiles":context,"capability_plans":capabilities,"temporal_profiles":temporal,"relationships":relationships,"specialist_dispatch":dispatch,"mandatory":True}
  # Candidate-only language planning: no raw conversation persistence.
  import os
  if os.environ.get("HDVIA_BETA3_COGNITION_PREVIEW","0")=="1":
   from language_interaction_engine import LanguageInteractionEngine
   profile=LanguageInteractionEngine().analyze(q)
   result["language_profile"]=profile
   result["communication_policy"]=profile["response_strategy"]
  return result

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
   t["reference_leads"]=list(dict.fromkeys([*t.get("reference_leads", []),
         *self.memory.reference_ids_for_task(t)]))
   pending.append(t)
  ranked=self.priority.rank([{**t,"freshness_need":1.0 if t["domain"] in {"WEATHER","CURRENT","ROUTE","SAFETY"} else .4,"user_demand":.5,"risk":.3,"change_rate":.4,"geo_relevance":1.0,"source_availability":.7,"gap_severity":.5} for t in pending])
  self.memory.remember_tasks(ranked[:50])
  return {"ok":True,"version":VERSION,"loop":{"current":"DISCOVER→ENTITY→CAPABILITY→ASK→PLAN→RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH","next":"RESEARCH","continuous":True},"questions":{"generated":len(qs)},"capability_profiles":capability_profiles,"context_profiles":context_profiles,"relationships":self.relationships.infer(context_profiles),"temporal_profiles":[self.temporal.analyze(str(e.get("entity") or e.get("name") or ""), str(e.get("question") or "")) for e in entities],"research":{"generated":len(tasks),"queued":len(ranked),"skipped_completed":skipped_completed,"tasks":ranked},"source_review":self.memory.source_review_queue(ranked),"policy":"SOURCE_BACKED_ONLY; UNVERIFIED_CLAIMS_ARE_NOT_PUBLISHED"}
 def execute_research_cycle(self,cycle:Dict[str,Any],*,max_tasks:int=12,source_limit:int=5,generate_followups:bool=True,followup_task_limit:int=100)->Dict[str,Any]:
  tasks=list((cycle.get("research") or {}).get("tasks") or [])[:max(1,int(max_tasks))]; collected=[]; remembered=verified=candidates=promoted=0; followup_tasks=[]; sync_events=0; skipped_completed=0; evidence_records_written=0; new_references=0
  for task in tasks:
   if self.completion_ledger.is_completed(task):
    skipped_completed += 1
    continue
   cap=self.capabilities.plan(str(task.get("entity") or ""), str(task.get("question") or ""), task.get("entity_type"), description=str(task.get("description") or "")); task["context_profile"]=self.context.classify(str(task.get("entity") or ""), str(task.get("question") or ""), task.get("entity_type"), description=str(task.get("description") or "")); task["temporal_profile"]=self.temporal.analyze(str(task.get("entity") or ""), str(task.get("question") or "")); task["capability_plan"]=cap
   result=run_internet_pipeline(task,self.collector,self.validation,self.evidence,self.promoter,self.events,self.knowledge_sync,source_limit=source_limit)
   discovery=(result.get("source_discovery") or {}).get("references", [])
   if discovery:
    saved=self.memory.remember_source_references(discovery, task=task)
    new_references+=saved["new"]
   review=result.get("reference_review")
   if isinstance(review,dict):
    result["reference_receipt"]=self.memory.remember_reference_review(task,review)
   evidence=result.get("evidence") or {}; promotion=result.get("promotion") or {}; obs=((result.get("fetch") or {}).get("sources") or []); observations=[o for o in (result.get("validation") or {}).get("observations",[]) if isinstance(o,dict)]
   held_for_review = promotion.get("reason") == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
   learning_evidence = ({**evidence, "status":"CANDIDATE_REVIEW"} if held_for_review else evidence)
   evidence_ledger_result = self.evidence_ledger.record(
    task, (result.get("fetch") or {}).get("observations") or [],
    status=learning_evidence.get("status", "CANDIDATE")
   )
   evidence_records_written += evidence_ledger_result.get("written", 0)
   if evidence.get("selected"):
    sel=evidence["selected"]; fs=learning_evidence.get("status","CANDIDATE"); self.memory.remember_claim(task.get("entity_id") or task.get("candidate_id") or task.get("entity") or "unknown",task.get("question") or "",sel.get("value"),source=sel.get("source","unknown"),confidence=evidence.get("confidence",0),status=fs); remembered+=1; verified+=int(fs=="VERIFIED"); candidates+=int(fs!="VERIFIED")
   promoted+=int(promotion.get("promoted",False)); sync_events+=len(result.get("events") or [])
   followups=self.adaptive.followups(task,learning_evidence) if generate_followups else []; evaluation=self.evaluator.evaluate(task,learning_evidence,followups)
   followup_tasks.extend(followups); self.learning_memory.remember(task,evaluation,{"source_count":evidence.get("independent_sources",0),"source_families":evidence.get("source_families",0),"status":learning_evidence.get("status")})
   self.completion_ledger.mark(task,evaluation,learning_evidence)
   collected.append({"task_id":task.get("task_id"),"entity":task.get("entity"),"question":task.get("question"),"internet_pipeline":result,"evaluation":evaluation,"evidence_ledger":evidence_ledger_result})
  next_tasks=[]
  if followup_tasks:
   next_tasks=self.research.plan(followup_tasks,max_tasks=max(1,min(max(1,int(followup_task_limit)),len(followup_tasks))))
   for t in next_tasks:
    t["reference_leads"]=list(dict.fromkeys([*t.get("reference_leads", []),
          *self.memory.reference_ids_for_task(t)]))
    self.memory.remember_task(t)
  return {"ok":True,"version":VERSION,"executed_tasks":len(collected),"skipped_completed_tasks":skipped_completed,"collected":collected,"remembered_claims":remembered,"verified_claims":verified,"candidate_claims":candidates,"promoted_claims":promoted,"followup_questions":len(followup_tasks),"next_research_tasks":len(next_tasks),"next_tasks":next_tasks,"knowledge_sync_events":sync_events,"evidence_records_written":evidence_records_written,"source_review":self.memory.source_review_queue(tasks),"source_discovery":{"new_references":new_references,"stored_references":len(self.memory.data.get("source_references", {})),"additional_external_calls":0,"publication_authorized":False},"loop_state":"RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH→RESEARCH","internet_acquisition":"2.4.1_HARDENED"}

 def health(self,records=None): return {"ok":True,"version":VERSION,"brains":{"entity":"READY","capability":"READY","applicability":"READY","question":"READY","research":"READY","validation":"READY","memory":"READY","gap":"READY","priority":"READY","media":"READY","geo":"READY","source_registry":"READY","evidence":"READY","verification_policy":"READY","knowledge_sync":"READY","research_memory":"READY","source_auto_discovery":"READY","source_expansion":"READY","knowledge_sync_engine":"READY"},"knowledge_health":self.health_engine.score(records or [])}
