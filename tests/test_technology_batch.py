import pytest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from hdvia_automation_control import Ledger,task_inputs,execute
from test_hdvia_automation_control import inputs
from release_integrity_signature import manifest,sign_manifest,verify_manifest

@pytest.mark.usefixtures("model_research_stop")
def test_parallel_executes_independent_stages_and_commits_serially(tmp_path):
    ledger=Ledger(tmp_path/"checkpoint.sqlite")
    try:
        q,t=inputs(4)
        ledger.seed(task_inputs(q,t))
        barrier=Barrier(2,timeout=4)
        def overlap(stage,data,parent=None):
            barrier.wait()
            return execute(stage,data,parent)
        with patch("hdvia_automation_control.execute",side_effect=overlap):
            report=ledger.parallel_cycle(max_starts=2,workers=2)
        assert report["starts"]==2 and report["peak_batch"]==2
        assert report["checkpoint_delta"]==2
        report=ledger.parallel_cycle(max_starts=8,workers=3)
        assert report["after"]["review_plans"]==4
        assert ledger.stats()["claims"]==8
        assert ledger.parallel_cycle()["starts"]==0
    finally:
        ledger.close()

@pytest.mark.usefixtures("model_research_stop")
def test_parallel_pause_and_budget(tmp_path):
    import pytest
    ledger=Ledger(tmp_path/"checkpoint.sqlite")
    try:
        q,t=inputs(4)
        ledger.seed(task_inputs(q,t))
        with pytest.raises(ValueError):
            ledger.parallel_cycle(workers=5)
        ledger.pause()
        assert ledger.parallel_cycle()["starts"]==0
        ledger.pause(False)
        assert ledger.parallel_cycle(max_starts=1,workers=4)["starts"]==1
    finally:
        ledger.close()

def test_signature_bound_to_trusted_key_checkout_and_bytes():
    key=Ed25519PrivateKey.generate()
    other=Ed25519PrivateKey.generate()
    checkout="a"*40
    artifacts={"knowledge-integrity.json":b'{"root":"example"}'}
    value=manifest(checkout,artifacts)
    signature=sign_manifest(value,key)
    assert verify_manifest(value,signature,key.public_key(),checkout=checkout,artifacts=artifacts)
    assert not verify_manifest(value,signature,other.public_key(),checkout=checkout,artifacts=artifacts)
    assert not verify_manifest(value,signature,key.public_key(),checkout="b"*40,artifacts=artifacts)
    assert not verify_manifest(value,signature,key.public_key(),checkout=checkout,artifacts={"knowledge-integrity.json":b"changed"})
    assert not verify_manifest({**value,"release_authorized":True},signature,key.public_key(),checkout=checkout,artifacts=artifacts)

def test_manifest_rejects_paths_and_invalid_checkout():
    import pytest
    for checkout,artifacts in (("notsha",{"x.json":b"x"}),("a"*40,{"../x.json":b"x"})):
        with pytest.raises(ValueError):
            manifest(checkout,artifacts)
