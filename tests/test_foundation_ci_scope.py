import pytest
from qa.clean_foundation_ci import require_scope

def test_clean_ci_is_exact_branch_and_isolated():
    sha="a"*40
    env={"GITHUB_SHA":sha,"GITHUB_REF":"refs/heads/1.0",
         "GITHUB_EVENT_NAME":"push","GITHUB_ACTIONS":"true",
         "GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
         "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"file",
         "HDVIA_TASK_CHECKPOINT_BACKEND":"file"}
    require_scope(env,sha)
    for key,value in (("GITHUB_REF","refs/heads/main"),
                      ("GITHUB_REF","refs/heads/qa/issue-59-release-gate"),
                      ("GITHUB_SHA","b"*40),("GITHUB_EVENT_NAME","workflow_dispatch"),
                      ("VERCEL_ENV","production"),("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres"),
                      ("DATABASE_URL","fixture"),("HDVIA_QA_KNOWLEDGE_DATABASE_URL","fixture")):
        with pytest.raises(RuntimeError):
            require_scope({**env,key:value},sha)
