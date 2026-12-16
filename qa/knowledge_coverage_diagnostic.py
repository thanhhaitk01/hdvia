"""Offline diagnostic, not a release gate or independent factual certification.
Keep the historical 300-case benchmark separate from a balanced national sample.
No source acquisition or publication is authorized by this diagnostic.
"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import json, os, sys, subprocess
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from selfqa_feedback_loop import offline
from conversation_engine import ConversationIntelligenceEngine
from province_data import PROVINCES_CURRENT
from self_qa_loop import evaluate_case

FACETS = {
    'GEOGRAPHY': '{name} nằm ở đâu?',
    'HISTORY': 'Các mốc lịch sử hình thành và biến đổi quan trọng của {name} là gì?',
    'CULTURE': 'Những giá trị văn hóa và nghề truyền thống tiêu biểu của {name} là gì?',
    'FOOD': 'Đặc sản tiêu biểu và cách thưởng thức các món đặc trưng ở {name} là gì?',
}
FLAGS={'VERCEL_ENV':'production','HDVIA_PUBLISHED_COGNITION':'1','HDVIA_BETA3_COGNITION_PREVIEW':'0','HDVIA_PREVIEW_TYPED_SEED':'0','HDVIA_AUTO_KNOWLEDGE_ENRICH':'0','HDVIA_AUTO_ENTITY_RESOLVE':'0','HDVIA_KNOWLEDGE_LEDGER_BACKEND':'file','HDVIA_TASK_CHECKPOINT_BACKEND':'file','HDVIA_AI_AUTO_ENRICH':'0'}

def run():
    rows=[]
    with offline(), patch.dict(os.environ, FLAGS):
        engine=ConversationIntelligenceEngine()
        for p in PROVINCES_CURRENT:
            for domain,template in FACETS.items():
                query=template.format(name=p['name'])
                result=engine.answer(query,allow_inline_research=False)
                grade=evaluate_case(query,domain,result)
                rows.append({'province_code':str(p['code']),'province':p['name'],'domain':domain,'query':query,'contract_pass':grade['ok'],'failures':grade['failures'],'data_status':result.get('data_status'),'answer':grade['answer'],
                         'quality_feedback':grade['quality_feedback']})
    by_domain={domain:{'cases':sum(r['domain']==domain for r in rows),'contract_pass':sum(r['domain']==domain and r['contract_pass'] for r in rows)} for domain in FACETS}
    return {'scope':'offline sample; contract scores are not factual certification; province names are from packaged catalogue; no simulated approval','publication_authorized':False,'province_count':len({r['province_code'] for r in rows}),'cases':len(rows),'contract_pass':sum(r['contract_pass'] for r in rows),'by_domain':by_domain,'data_status':dict(Counter(str(r['data_status']) for r in rows)),'failures':dict(Counter(f for r in rows for f in r['failures'])),'rows':rows}

if __name__=='__main__':
    # Standalone invocation is also useful locally. CI pins the checkout SHA
    # and records this diagnostic separately from the unchanged release gate.
    target = os.environ.get("SELFQA_TARGET_SHA")
    if target:
        actual = subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
        if actual != target:
            raise SystemExit("National diagnostic checkout mismatch")
        if os.environ.get("HDVIA_AUTOMATION_STOP") == "1":
            raise SystemExit("Paused")
    report = run()
    report["target_sha"] = target
    report["independent_semantic_review"] = "PENDING"
    print(json.dumps(report,ensure_ascii=False,indent=2))
