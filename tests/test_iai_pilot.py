import json
import pytest
from hdvia_neural.example import examples
from hdvia_neural.pilot import authorize, ingest, execute

def allowance():
    return dict(month_limit=500, reserved=400, spent=15, fixed_fees=5,
                hourly=20, billing_seconds=3600, shutdown_seconds=300,
                benchmarked=True, provider_stop=True)


def test_hac_includes_billing_increment_stop_window_and_prior_spend():
    assert authorize("cuda", 4*3600-300, allowance()) == 80
    for update in ({"hourly":0},{"provider_stop":False},{"benchmarked":False},
                   {"reserved":True},{"fixed_fees":6},{"spent":-1},{"unexpected":True}):
        with pytest.raises(ValueError):
            authorize("cuda", 4*3600-300, {**allowance(), **update})
    with pytest.raises(ValueError):
        authorize("cuda", 4*3600-299, allowance())
    with pytest.raises(ValueError):
        authorize("cuda", 10, None)
    assert authorize("cpu", 1, None) == 0


def dataset(tmp_path, rows):
    path=tmp_path/"examples.training.jsonl"
    path.write_text("".join(json.dumps(row)+"\n" for row in rows), encoding="utf-8")
    return path


def test_ingest_rejects_unreviewed_private_and_cross_split_before_training(tmp_path):
    source=list(examples())
    for edit in ({"source":"approved"}, {"email":"unknown"}, {"label":"someone@example.invalid"},
                 {"text":"private@example.invalid"}, {"group":source[0]["group"]},
                 {"id":source[0]["id"]}, {"text":source[0]["text"]}, {"split":"acceptance"}):
        case=next(row for row in source if row["split"]=="test")
        rows=[{**row, **edit} if row is case else row for row in source]
        with pytest.raises(ValueError):
            ingest(dataset(tmp_path,rows))
    assert not list(tmp_path.glob("*.npz"))


def test_disk_and_approval_gate_precedes_computation(tmp_path,monkeypatch):
    path=dataset(tmp_path,examples())
    monkeypatch.setattr("hdvia_neural.pilot.shutil.disk_usage",lambda p: type("Space",(),{"free":1}))
    with pytest.raises(ValueError, match="space"):
        execute(path,tmp_path/"run",seconds=10)
    assert not (tmp_path/"run").exists()


def test_full_experiment_no_release_no_silent_reuse(tmp_path):
    pytest.importorskip("numpy")
    path=dataset(tmp_path,examples())
    out=tmp_path/"demo"
    result=execute(path,out,epochs=2,seconds=30)
    assert result["evaluation"]["cases"]==26 and len(result["evaluation"]["by_head"])==6
    assert result["release_authorized"] is False and result["source"]=="synthetic"
    assert result["training"]["epochs_completed"]==2
    assert result["database_write_bytes"]==0
    assert json.loads((out/"receipt.training.json").read_text())==result
    with pytest.raises(FileExistsError):
        execute(path,out,epochs=2,seconds=30)
