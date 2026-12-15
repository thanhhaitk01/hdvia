"""Read-only Internet sample replay through the existing research orchestrator."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os

def replay(sha, samples):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from selfqa_feedback_loop import offline
    from hdvia_evolution_control import capability_review
    forbidden = ('DATABASE_URL','POSTGRES_URL','NEON_DATABASE_URL',
                 'NEON_POSTGRES_URL','NEON_DATABASE_URL_UNPOOLED',
                 'HDVIA_PREVIEW_DATABASE_URL','VERCEL','OPENAI_API_KEY',
                 'GEMINI_API_KEY','ANTHROPIC_API_KEY')
    if any(os.environ.get(key) for key in forbidden):
        raise RuntimeError("Unexpected non-isolated configuration")
    cases = (
        ('weather_7_days','open_meteo','WEATHER','Dự báo thời tiết 7 ngày Đà Nẵng'),
        ('route_da_nang_hoi_an','osrm','ROUTE','Khoảng cách và thời gian ước tính Đà Nẵng – Hội An'),
    )
    rows = []
    with TemporaryDirectory(prefix='hdvia-live-qa-') as directory, patch.dict(
        os.environ, {'HDVIA_TASK_CHECKPOINT_BACKEND':'file','HDVIA_RUNTIME_ROOT':directory}
    ), offline():
        root = Path(directory)
        orch = IntelligenceOrchestrator(root, runtime_root=root)
        for name, source, domain, question in cases:
            captured = samples[name]
            assert captured.get('ok') is True
            task = {'task_id':'qa:live:'+name,'question_id':'qa:live:'+name,
                    'entity':'Đà Nẵng','entity_id':'dst:da-nang',
                    'domain':domain,'question':question,'lat':16.05,'lon':108.20,
                    'route_coords':'108.20,16.05;108.33,15.88',
                    'review_lane':True,'review_source_allowlist':[source],
                    'publication_policy':'REVIEW_REQUIRED',
                    'curator_approved_for_publication':False}
            seen = []
            def retained_call(key, entity, query, context):
                assert key == source and not seen
                seen.append(key)
                return deepcopy(captured)
            with patch.object(orch.collector, '_call', side_effect=retained_call):
                result = orch.execute_research_cycle({'research':{'tasks':[task]}},
                    max_tasks=1,source_limit=1,generate_followups=False)
            assert seen == [source] and result['executed_tasks']==1
            row, = result['collected']
            evidence = row['internet_pipeline']['evidence']
            evaluation = row['evaluation']
            assert evidence['status']=='VERIFIED' and evidence['source_families']==1
            assert result['promoted_claims']==0
            assert evaluation['quality_state']=='WAITING_CURATOR'
            assert evaluation['publication_authorized'] is False
            assert evaluation['quality_gap_closed'] is False
            assert orch.completion_ledger.get(task)['quality_state']=='WAITING_CURATOR'
            # Exercise the new freshness gate on exact observations produced
            # from the real provider response, without a second network call.
            from datetime import datetime, timezone, timedelta
            from evidence_engine import EvidenceEngine
            from internet_acquisition_pipeline import freshness_policy
            observed=row['internet_pipeline']['fetch']['observations']
            eligible, rejected=EvidenceEngine.partition_task_observations(task,observed,requires_live=True)
            assert eligible and not rejected
            now=datetime.now(timezone.utc)
            ttl=freshness_policy(domain)['ttl_minutes']
            invalid_times=((None,'MISSING_ACCESS_TIME'),
                           ((now-timedelta(minutes=ttl+1)).isoformat(),'STALE_ACCESS_TIME'),
                           ((now+timedelta(minutes=5)).isoformat(),'FUTURE_ACCESS_TIME'))
            for stamp, reason in invalid_times:
                accepted, denied=EvidenceEngine.partition_task_observations(
                    task,[{**item,'accessed_at':stamp} for item in eligible],requires_live=True)
                assert not accepted and len(denied)==len(eligible)
                assert all(item['reason']==reason for item in denied)
            rows.append({'case':name,'source':source,'evidence_status':evidence['status'],
                         'freshness_negative_controls':len(invalid_times),
                         'quality_state':evaluation['quality_state'],
                         'publication_authorized':False})
        assert not (root/'data/warehouse/validated_knowledge.jsonl').exists()
    # Evidence here is limited to the two operational samples, not acceptance.
    observation={'sha':sha,'outcome':'success','evidence_id':'qa:live-evidence-replay'}
    plan=capability_review(sha, {'03':observation,'10':observation})
    return {'sha':sha,'scope':'TWO_LIVE_PROVIDER_RESPONSES_REPLAYED_OFFLINE',
            'cases':rows,'additional_network_calls':0,'production_writes':0,
            'processes_with_sample_evidence':2,'inventory_total':len(plan['processes']),
            'formal_acceptance':plan['formal_acceptance'],'release_authorized':False,
            'answer_quality_certified':False}
