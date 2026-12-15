import unittest
from qa.preview_unified_cycle import require_scope,BRANCH

class UnifiedPreviewScopeTests(unittest.TestCase):
    def test_requires_manual_exact_scope(self):
        sha="a"*40
        env={"HDVIA_UNIFIED_PREVIEW_SHA":sha,"GITHUB_SHA":sha,"GITHUB_ACTIONS":"true",
             "GITHUB_REPOSITORY":"thanhhaitk01/hdvia","GITHUB_EVENT_NAME":"workflow_dispatch",
             "GITHUB_REF":BRANCH,"VERCEL_ENV":"qa","HDVIA_AUTOMATION_STOP":"0",
             "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres"}
        require_scope(env,sha)
        for key,value in (("VERCEL_ENV","production"),("GITHUB_REF","refs/heads/main"),
                          ("GITHUB_EVENT_NAME","pull_request"),("HDVIA_UNIFIED_PREVIEW_SHA","b"*40),
                          ("HDVIA_AUTOMATION_STOP","1"),("HDVIA_TASK_CHECKPOINT_BACKEND","file")):
            with self.subTest(key=key),self.assertRaises(RuntimeError):
                require_scope({**env,key:value},sha)
