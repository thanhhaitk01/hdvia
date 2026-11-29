import workflow_resilience as wr
def test_missing_secret_is_degraded_not_failure():
    r=wr.call_json('','','/api/test',{'limit':1}); assert r['ok'] and r['status']=='DEGRADED'
def test_state_is_written(tmp_path,monkeypatch):
    monkeypatch.setattr(wr,'STATE_DIR',tmp_path); s=wr.save_state('x','DEGRADED',reason='test'); assert s['status']=='DEGRADED'
