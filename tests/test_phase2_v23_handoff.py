import pytest
import copy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from phase2_v23_handoff import scope_rows,plan,cycle,COUNTS

SCOPE=json.loads((Path(__file__).resolve().parents[1]/"qa/phase2-v23-handoff-scope.json").read_text())
class Provider:
    def __init__(self,ok=True):self.calls=0;self.ok=ok
    def get(self,path,params,timeout):
        self.calls+=1
        assert path=="/w/api.php" and params["maxlag"]==5 and params["srnamespace"]==0
        return {"ok":self.ok,"data":{"query":{"search":[{"pageid":1,"title":"Test","ns":0},{"pageid":1,"title":"Duplicate","ns":0}]}}}
class HandoffTests(unittest.TestCase):
    def test_scope(self):
        rows=plan(SCOPE)
        self.assertEqual(len(rows),1360)
        self.assertEqual(len({r["task_id"] for r in rows}),1360)
        self.assertEqual(sum(r["lane"]=="DEPTH" for r in rows),251)
        self.assertEqual(sum(r["lane"]=="EXACT_CLAIM" for r in rows),696)
        self.assertTrue(all(r["publication_authorized"] is False for r in rows))
    @pytest.mark.usefixtures("model_research_stop")
    def test_resume_and_no_duplicate(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"checkpoint.json";provider=Provider()
            a=cycle(SCOPE,p,provider,max_calls=25)
            self.assertEqual(a["depth_cells_discovered"],25)
            b=cycle(SCOPE,p,provider)
            self.assertEqual(b["depth_cells_discovered"],251)
            self.assertEqual(b["new_searches_completed"],226)
            c=cycle(SCOPE,p,provider)
            self.assertEqual(c["provider_calls"],0)
            self.assertEqual(provider.calls,251)
            self.assertEqual(c["verified_facts"],0)
            self.assertEqual(c["exact_claim_cells_waiting"],696)
    @pytest.mark.usefixtures("model_research_stop")
    def test_stop_and_provider_failure(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"checkpoint.json";provider=Provider(False)
            with patch.dict(self.model_stop_settings,{"HDVIA_AUTOMATION_STOP":"1"}):
                self.assertEqual(cycle(SCOPE,p,provider)["provider_calls"],0)
                self.assertEqual(provider.calls, 0)
                self.assertFalse(p.exists())
            a=cycle(SCOPE,p,provider)
            self.assertEqual(a["stop_reason"],"PROVIDER_ERROR_OR_RATE_LIMIT")
            self.assertEqual(a["depth_cells_discovered"],0)
    def test_scope_overlap_or_publication_rejected(self):
        s=copy.deepcopy(SCOPE);s["publication_authorized"]=True
        with self.assertRaises(ValueError):scope_rows(s)
        s=copy.deepcopy(SCOPE);s["scope"]["01"][0]=s["scope"]["01"][1]
        with self.assertRaises(ValueError):scope_rows(s)
if __name__=="__main__":unittest.main()
