import copy
import unittest
from unittest.mock import patch
from neural_runtime_shadow import observe_screened

class Session:
    def __init__(self,fail=None):
        self.seen=[];self.fail=fail
    def review(self,group,**kwargs):
        self.seen.append(group)
        if group=="metacognition": kwargs["result"]["answer"]="changed shadow copy"
        if group==self.fail: raise ValueError("private question should not leak")
        return {k:False for k in ("dispatch_authorized","publication_authorized",
                                  "deployment_authorized","acceptance_credit","release_authorized")}

class RuntimeShadow(unittest.TestCase):
    def test_enabled_review_no_content_or_mutation(self):
        s=Session("language"); result={"answer":"private answer","data_status":"PARTIAL"}
        before=copy.deepcopy(result); logs=[]
        r=observe_screened("private question",result,emit=logs.append,
            env={"HDVIA_NEURAL_RUNTIME":"shadow","HDVIA_NEURAL_SAMPLE_PERCENT":"1"},draw=lambda n:0,load=lambda e:s)
        self.assertEqual(result,before)
        self.assertEqual(len(s.seen),6)
        self.assertEqual(r["failed"],["language"])
        self.assertEqual(len(r["completed"]),5)
        self.assertEqual(len(r["not_applicable"]),5)
        self.assertNotIn("private",logs[0])
        self.assertFalse(r["response_changed"])
    def test_default_out_of_sample_and_bad_limits(self):
        def no(*args): raise AssertionError("unexpected load")
        for env,draw in [({},0),({"HDVIA_NEURAL_RUNTIME":"shadow","HDVIA_NEURAL_SAMPLE_PERCENT":"6"},0),
                         ({"HDVIA_NEURAL_RUNTIME":"shadow","HDVIA_NEURAL_SAMPLE_PERCENT":"1"},1)]:
            self.assertIsNone(observe_screened("question",{},emit=no,env=env,draw=lambda n:draw,load=no))
    def test_neon_mode_loads_exact_pin_once(self):
        import neural_runtime_shadow as shadow
        env={"HDVIA_NEURAL_PACK_SHA256":"a"*64}
        sentinel=Session()
        with patch.object(shadow,"_CACHE",None), patch.object(shadow,"_CACHE_KEY",None), patch.object(shadow,"_FAILED_UNTIL",0), patch("neural_runtime_pack.read_neon",return_value=sentinel) as read:
            self.assertIs(shadow._load(env),sentinel)
            self.assertIs(shadow._load(env),sentinel)
            read.assert_called_once_with("a"*64)
    def test_missing_checkpoint_fails_open(self):
        logs=[]
        r=observe_screened("question",{},emit=logs.append,
            env={"HDVIA_NEURAL_RUNTIME":"shadow","HDVIA_NEURAL_SAMPLE_PERCENT":"1"},draw=lambda n:0)
        self.assertFalse(r["loaded"])
        self.assertEqual(r["failed"],["checkpoint_load"])
        self.assertEqual(len(logs),1)

if __name__=="__main__": unittest.main()
