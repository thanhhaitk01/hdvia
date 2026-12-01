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
from source_registry import status as source_registry_status
from source_research_engine import SourceResearchEngine
from evidence_engine import EvidenceEngine
from adaptive_research_engine import AdaptiveResearchEngine
from knowledge_promotion_engine import KnowledgePromotionEngine
from research_result_evaluator import ResearchResultEvaluator
from knowledge_event_bus import KnowledgeEventBus
from autonomous_learning_memory import AutonomousLearningMemory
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
import json
from pathlib import Path
VERSION="2.4.1"
class IntelligenceOrchestrator:
 VERSION=VERSION
 def __init__(self,root):
  self.questions=QuestionBrain(); self.research=ResearchBrain(); self.validation=ValidationBrain(); self.memory=MemoryBrain(root); self.gaps=KnowledgeGapEngine(); self.priority=LearningPriorityEngine(); self.health_engine=KnowledgeHealth(); self.collector=SourceResearchEngine(); self.evidence=EvidenceEngine(); self.adaptive=AdaptiveResearchEngine(); self.promoter=KnowledgePromotionEngine(root); self.evaluator=ResearchResultEvaluator(); self.events=KnowledgeEventBus(root); self.learning_memory=AutonomousLearningMemory(root); self.source_discovery=SourceAutoDiscoveryEngine(self.collector); self.knowledge_sync=KnowledgeSyncEngine(root); self.capabilities=EntityCapabilityEngine(); self.applicability=DataApplicabilityEngine(); self.source_expansion=SourceExpansionEngine(__import__("source_registry",fromlist=["SOURCES"]).SOURCES,self.collector.connector_manager); self.context=EntityContextEngine(); self.relationships=RelationshipIntelligenceEngine(); self.temporal=TemporalEntityEngine(); self.historical=HistoricalContextEngine(); self.journey24=JourneyIntelligence24(); self.depth=KnowledgeDepthEngine()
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
  return {"version":VERSION,"query":q,"stage":"DISCOVER→ENTITY→CONTEXT→CAPABILITY→ROUTING","context_profiles":context,"capability_plans":capabilities,"temporal_profiles":temporal,"relationships":relationships,"specialist_dispatch":dispatch,"mandatory":True}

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
  ranked=self.priority.rank([{**t,"freshness_need":1.0 if t["domain"] in {"WEATHER","CURRENT","ROUTE","SAFETY"} else .4,"user_demand":.5,"risk":.3,"change_rate":.4,"geo_relevance":1.0,"source_availability":.7,"gap_severity":.5} for t in tasks])
  for t in ranked:self.memory.remember_task(t)
  return {"ok":True,"version":VERSION,"loop":{"current":"DISCOVER→ENTITY→CAPABILITY→ASK→PLAN→RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH","next":"RESEARCH","continuous":True},"questions":{"generated":len(qs)},"capability_profiles":capability_profiles,"context_profiles":context_profiles,"relationships":self.relationships.infer(context_profiles),"temporal_profiles":[self.temporal.analyze(str(e.get("entity") or e.get("name") or ""), str(e.get("question") or "")) for e in entities],"research":{"queued":len(ranked),"tasks":ranked},"policy":"SOURCE_BACKED_ONLY; UNVERIFIED_CLAIMS_ARE_NOT_PUBLISHED","source_registry":source_registry_status(),"source_discovery":self.source_discovery.discover(),"source_expansion":self.source_expansion.plan()}
 def _verified_current_for_task(self,task:Dict[str,Any])->bool:
  """Suppress repeat research for static questions already verified.
  Time-sensitive questions remain eligible for refresh on every cycle.
  """
  q=str(task.get("question") or "").strip()
  entity=str(task.get("entity") or "").strip()
  if not q or not entity:
   return False
  temporal=self.temporal.analyze(entity,q)
  if temporal.get("is_temporal") or temporal.get("time_sensitive"):
   return False
  path=Path(self.promoter.path)
  if not path.exists():
   return False
  try:
   with path.open("r",encoding="utf-8") as fh:
    for line in fh:
     line=line.strip()
     if not line: continue
     try: row=json.loads(line)
     except json.JSONDecodeError: continue
     if str(row.get("entity") or "").strip()==entity and str(row.get("question") or "").strip()==q and row.get("status")=="VERIFIED":
      return True
  except OSError:
   return False
  return False

 def execute_research_cycle(self,cycle:Dict[str,Any],*,max_tasks:int=12,source_limit:int=5)->Dict[str,Any]:
  tasks=list((cycle.get("research") or {}).get("tasks") or [])[:max(1,int(max_tasks))]; collected=[]; remembered=verified=candidates=promoted=0; followup_tasks=[]; sync_events=0; skipped_verified=0
  runnable=[]
  for task in tasks:
   if self._verified_current_for_task(task):
    skipped_verified += 1
    collected.append({"task_id":task.get("task_id"),"entity":task.get("entity"),"question":task.get("question"),"status":"SKIPPED_ALREADY_VERIFIED","evaluation":{"decision":"DONE","reason":"ALREADY_VERIFIED_CURRENT"}})
   else:
    runnable.append(task)
  for task in runnable:
  for task in tasks:
   cap=self.capabilities.plan(str(task.get("entity") or ""), str(task.get("question") or ""), task.get("entity_type"), description=str(task.get("description") or "")); task["context_profile"]=self.context.classify(str(task.get("entity") or ""), str(task.get("question") or ""), task.get("entity_type"), description=str(task.get("description") or "")); task["temporal_profile"]=self.temporal.analyze(str(task.get("entity") or ""), str(task.get("question") or "")); task["capability_plan"]=cap
   result=run_internet_pipeline(task,self.collector,self.validation,self.evidence,self.promoter,self.events,self.knowledge_sync,source_limit=source_limit)
   evidence=result.get("evidence") or {}; promotion=result.get("promotion") or {}; obs=((result.get("fetch") or {}).get("sources") or []); observations=[o for o in (result.get("validation") or {}).get("observations",[]) if isinstance(o,dict)]
   if evidence.get("selected"):
    sel=evidence["selected"]; fs=evidence.get("status","CANDIDATE"); self.memory.remember_claim(task.get("entity_id") or task.get("entity") or "unknown",task.get("question") or "",sel.get("value"),source=sel.get("source","unknown"),confidence=evidence.get("confidence",0),status=fs); remembered+=1; verified+=int(fs=="VERIFIED"); candidates+=int(fs!="VERIFIED")
   promoted+=int(promotion.get("promoted",False)); sync_events+=len(result.get("events") or [])
   followups=self.adaptive.followups(task,evidence); evaluation=self.evaluator.evaluate(task,evidence,followups)
   followup_tasks.extend(followups); self.learning_memory.remember(task,evaluation,{"source_count":evidence.get("independent_sources",0),"source_families":evidence.get("source_families",0),"status":evidence.get("status")})
   collected.append({"task_id":task.get("task_id"),"entity":task.get("entity"),"question":task.get("question"),"internet_pipeline":result,"evaluation":evaluation})
  next_tasks=[]
  if followup_tasks:
   next_tasks=self.research.plan(followup_tasks,max_tasks=max(1,min(100,len(followup_tasks))))
   for t in next_tasks:self.memory.remember_task(t)
  return {"ok":True,"version":VERSION,"executed_tasks":len(runnable),"scheduled_tasks":len(tasks),"skipped_verified_tasks":skipped_verified,"collected":collected,"remembered_claims":remembered,"verified_claims":verified,"candidate_claims":candidates,"promoted_claims":promoted,"followup_questions":len(followup_tasks),"next_research_tasks":len(next_tasks),"next_tasks":next_tasks,"knowledge_sync_events":sync_events,"loop_state":"RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH→RESEARCH","internet_acquisition":"2.4.1_HARDENED"}

 def health(self,records=None): return {"ok":True,"version":VERSION,"brains":{"entity":"READY","capability":"READY","applicability":"READY","question":"READY","research":"READY","validation":"READY","memory":"READY","gap":"READY","priority":"READY","media":"READY","geo":"READY","source_registry":"READY","evidence":"READY","verification_policy":"READY","knowledge_sync":"READY","research_memory":"READY","source_auto_discovery":"READY","source_expansion":"READY","knowledge_sync_engine":"READY"},"knowledge_health":self.health_engine.score(records or [])}
