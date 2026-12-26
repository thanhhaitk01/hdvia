import os
from uuid import UUID
from unittest.mock import patch
import pytest
from qa import reviewed_qa_preflight as p


EPOCH = UUID("d12b1566-e94b-4da2-921b-40d98424d31c")


@pytest.fixture
def probe():
    env = dict(HDVIA_QA_EXPECTED_HOST="qa.example.invalid", HDVIA_QA_EXPECTED_DATABASE="qa_test",
               HDVIA_QA_EXPECTED_EPOCH=str(EPOCH), VERCEL_ENV="qa", HDVIA_AUTOMATION_STOP="1",
               HDVIA_KNOWLEDGE_LEDGER_BACKEND="postgres", HDVIA_TASK_CHECKPOINT_BACKEND="postgres",
               HDVIA_UNIFIED_PREVIEW_SHA="a"*40, HDVIA_QA_EXPECTED_WORKER_ROLE="readonly_probe",
               HDVIA_QA_KNOWLEDGE_DATABASE_URL="sensitive-placeholder")
    with patch.dict(os.environ, env, clear=True), patch.object(p, "checkout_matches", return_value=True) as git, \
            patch.object(p,"configured_postgres") as db, patch.object(p,"require_worker_permissions") as role, \
            patch.object(p,"inspect_worker") as inspect:
        db.return_value._driver.conninfo.conninfo_to_dict.return_value = dict(
            host="qa.example.invalid", dbname="qa_test", user="readonly_probe", sslmode="require")
        inspect.return_value = dict(schema_present=True, checkpoint_read=True, ledger_preflight_pass=True,
            alignment=dict(expected_records=2, current_records=2, expected_public_records=1,
                           current_public_records=1, exact_expected=2, all_expected_exact=True))
        db.return_value.scoped_version.return_value = (EPOCH, 42)
        yield git,db,role,inspect


@pytest.mark.parametrize("key,val", [
    ("VERCEL_ENV","production"),("VERCEL_ENV","preview"),("HDVIA_AUTOMATION_STOP","0"),
    ("HDVIA_UNIFIED_PREVIEW_SHA","abc"),("HDVIA_QA_EXPECTED_WORKER_ROLE",""),
    ("HDVIA_KNOWLEDGE_LEDGER_BACKEND","file"),("HDVIA_TASK_CHECKPOINT_BACKEND","file"),
    ("HDVIA_PRODUCTION_KNOWLEDGE_READ_URL","private"),("HDVIA_PREVIEW_DATABASE_URL","private"),
    ("HDVIA_QA_KNOWLEDGE_DATABASE_URL","")])
def test_fail_before_connect(probe,key,val):
    os.environ[key]=val
    assert p.inspect_stopped(".")["state"]=="HOLD"
    probe[1].assert_not_called()


def test_wrong_checkout(probe):
    probe[0].return_value=False
    assert p.inspect_stopped(".")["stage"]=="checkout"
    probe[1].assert_not_called()


@pytest.mark.parametrize("k,v",[("all_expected_exact", False),("current_public_records",0),
    ("expected_public_records",0),("exact_expected",1),("current_records",None)])
def test_inventory_hold(probe,k,v):
    probe[3].return_value["alignment"][k]=v
    assert p.inspect_stopped(".")["state"]=="HOLD"


@pytest.mark.parametrize("index",[0,1,2,3])
def test_redaction(probe,index):
    probe[index].side_effect=RuntimeError("sensitive-placeholder")
    r=p.inspect_stopped(".")
    assert r["state"]=="HOLD" and "sensitive-placeholder" not in str(r)


def test_checkout_changed(probe):
    probe[0].side_effect=[True,False]
    assert p.inspect_stopped(".")["state"]=="HOLD"


def test_not_release(probe):
    r=p.inspect_stopped(".")
    assert r["state"]=="INVENTORY_MATCH_ONLY" and r["web_acceptance"]=="PENDING"
    assert not any(r[k] for k in ("execution_authorized","publication_authorized","deployment_authorized"))
    probe[2].assert_called_once_with(probe[1].return_value,expected_role="readonly_probe")
    assert probe[3].call_args.args[-1]=="a"*40


@pytest.mark.parametrize("new",[(EPOCH,43),("other",42),None])
def test_changed_generation_or_epoch(probe, new):
    probe[1].return_value.scoped_version.side_effect = [(EPOCH,42),new]
    result = p.inspect_stopped(".")
    assert result["stage"]=="recheck" and result["state"]=="HOLD"


def test_valid_technical_checkout(tmp_path):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git",*args],cwd=tmp_path,text=True).strip()
    git("init","-q")
    git("-c","user.name=QA","-c","user.email=example@example.invalid",
        "commit","--allow-empty","-m","technical fixture")
    sha=git("rev-parse","HEAD")
    assert p.checkout_matches(tmp_path, sha)
    assert not p.checkout_matches(tmp_path, "0"*40)
    (tmp_path/"unexpected").write_text("changed")
    assert not p.checkout_matches(tmp_path,sha)


@pytest.mark.parametrize("bad", ["", "invalid", str(UUID(int=0))])
def test_missing_or_invalid_reviewed_epoch(probe, bad):
    os.environ["HDVIA_QA_EXPECTED_EPOCH"] = bad
    assert p.inspect_stopped(".")["state"] == "HOLD"
    probe[1].assert_not_called()


@pytest.mark.parametrize("version", [(UUID(int=1), 42), (EPOCH, -1), (EPOCH, True)])
def test_reject_unreviewed_version_before_snapshot(probe, version):
    probe[1].return_value.scoped_version.return_value = version
    report = p.inspect_stopped(".")
    assert report["state"] == "HOLD" and report["stage"] == "ledger_version"
    assert str(EPOCH) not in str(report)
    probe[3].assert_not_called()


def test_impossible_public_total(probe):
    probe[3].return_value["alignment"]["current_public_records"] = 3
    assert p.inspect_stopped(".")["state"] == "HOLD"


@pytest.mark.parametrize("sha", ["", "b"*40])
def test_github_run_must_match_checkout(probe, sha):
    os.environ.update(GITHUB_ACTIONS="true", GITHUB_SHA=sha)
    assert p.inspect_stopped(".")["state"] == "HOLD"
    probe[1].assert_not_called()


@pytest.mark.parametrize("field,value", [
    ("host", "other.example.invalid"), ("hostaddr", "192.0.2.1"),
    ("dbname", "other"), ("user", "other_role"), ("port", "5433"),
    ("service", "other"), ("options", "endpoint=other"), ("sslmode", "disable"),
])
def test_reject_target_before_database_access(probe, field, value):
    ledger = probe[1].return_value
    ledger._driver.conninfo.conninfo_to_dict.return_value[field] = value
    result = p.inspect_stopped(".")
    assert result["state"] == "HOLD" and result["stage"] == "target"
    assert "sensitive-placeholder" not in str(result)
    probe[2].assert_not_called()
    ledger.scoped_version.assert_not_called()
    probe[3].assert_not_called()


@pytest.mark.parametrize("key", ["PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGPORT"])
def test_conflicting_defaults(probe, key):
    os.environ[key] = "other"
    assert p.inspect_stopped(".")["state"] == "HOLD"
    probe[2].assert_not_called()


@pytest.mark.parametrize("key", ["HDVIA_QA_EXPECTED_HOST", "HDVIA_QA_EXPECTED_DATABASE"])
def test_no_unreviewed_target(probe, key):
    del os.environ[key]
    assert key in p.inspect_stopped(".")["unmet"]
    probe[1].assert_not_called()


def test_driver_parses_without_connecting(probe):
    driver = pytest.importorskip("psycopg")
    from knowledge_ledger import PostgresKnowledgeLedger
    with patch.object(driver, "connect", side_effect=AssertionError) as connect:
        url = "postgresql://readonly_probe@qa.example.invalid:5432/qa_test?sslmode=require"
        assert p.target_matches(PostgresKnowledgeLedger(url), os.environ)
        for suffix in ("&host=other.invalid", "&dbname=other", "&user=other", "&sslmode=disable"):
            assert not p.target_matches(PostgresKnowledgeLedger(url + suffix), os.environ)
        connect.assert_not_called()
