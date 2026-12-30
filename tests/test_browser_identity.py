"""Preserve the identity of the runtime actually exercised by each workflow."""
import io
import json
import sys

import pytest
from qa import browser_identity as identity


HEAD = "a" * 40
TREE = "b" * 40
RESPONSE = {"service": "HDVIA", "commit": HEAD, "version": "HDVIA 1.0"}
PROOF = dict(event_sha=HEAD, checkout_sha=HEAD, tree_sha=TREE, production_write=False,
             release_authorized=False, run_id="12", run_attempt="1", job="browser")


@pytest.mark.parametrize("change", [
    {"service": "another"}, {"version": "HDVIA 2"}, {"commit": "d"*40}, {"commit": ""},
])
def test_mismatch_fails_even_at_a_healthy_endpoint(change):
    with pytest.raises(ValueError):
        identity.check(json.dumps(dict(RESPONSE, **change)), PROOF, HEAD, TREE, "1.0", HEAD, "online")


@pytest.mark.parametrize("change", [
    {"checkout_sha": "f"*40}, {"event_sha": "d"*40}, {"tree_sha": "c"*40},
    {"production_write": True}, {"release_authorized": True},
])
def test_browser_checkout_must_match_proof(change):
    with pytest.raises(ValueError):
        identity.check(json.dumps(RESPONSE), {**PROOF, **change}, HEAD, TREE, "1.0", HEAD, "isolated")


@pytest.mark.parametrize("raw", [
    '{"commit":"old",' + json.dumps(RESPONSE)[1:],
    json.dumps(RESPONSE) + " "*4097, "[]", "<html>login</html>"
])
def test_no_untrusted_or_ambiguous_http_body(raw):
    with pytest.raises(ValueError):
        identity.check(raw, PROOF, HEAD, TREE, "1.0", HEAD, "isolated")


@pytest.mark.parametrize("drift", ["commit", "version", "attempt", "job", "scope", "missing", None])
def test_before_and_after_are_one_run(tmp_path, monkeypatch, drift, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_SHA", HEAD)
    monkeypatch.setenv("GITHUB_RUN_ID", "12")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setenv("GITHUB_JOB", "browser")
    monkeypatch.setattr(identity.subprocess, "check_output", lambda *a, **kw: f"{HEAD}\n{TREE}\n")
    (tmp_path / "VERSION").write_text("1.0\n")
    receipt = tmp_path / "workflow-version.json"
    receipt.write_text(json.dumps(PROOF))
    def invoke(stage, scope="isolated", **patch):
        if scope == "online":
            content = json.dumps({**RESPONSE, **patch}).encode() + b"\n200\nno-store"
        else:
            content = json.dumps({**RESPONSE, "ignored": "not-for-logs", **patch}).encode()
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(content)))
        monkeypatch.setattr(sys, "argv", ["browser_identity", scope, stage, str(tmp_path)])
        identity.main()
    if drift != "missing":
        invoke("before")
    if drift == "attempt":
        monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    if drift == "job":
        receipt.write_text(json.dumps(dict(PROOF, job="other")))
    if drift:
        with pytest.raises(SystemExit) as error:
            invoke("after", "online" if drift == "scope" else "isolated",
                   **({drift: "d"*40} if drift in {"commit", "version"} else {}))
        assert error.value.code == 1 and not (tmp_path / "after.json").exists()
    else:
        invoke("after")
        start = (tmp_path / "before.json").read_text()
        assert (tmp_path / "after.json").read_text() == start and "not-for-logs" not in start
        assert json.loads(start)["release_authorized"] is False
    assert "not-for-logs" not in repr(capsys.readouterr())


@pytest.mark.parametrize("suffix", [
    b"", b"\n202\nno-store", b"\n302\nno-store", b"\n200\n", b"\n200\nno-cache",
    b"\n200\nprivate, x-no-store", b"\n200\nno-store=true", b"\n200\nno-store" + b" " * 8192,
    b"\n200\nno-store", b"\n200\nPrivate, No-Store",
])
def test_online_requires_status_and_non_cacheable_identity(tmp_path, monkeypatch, suffix, capsys):
    monkeypatch.chdir(tmp_path)
    for key, value in (("SHA", HEAD), ("RUN_ID", "12"), ("RUN_ATTEMPT", "1"), ("JOB", "browser")):
        monkeypatch.setenv("GITHUB_" + key, value)
    monkeypatch.setattr(identity.subprocess, "check_output", lambda *a, **kw: f"{HEAD}\n{TREE}\n")
    (tmp_path / "VERSION").write_text("1.0\n")
    (tmp_path / "workflow-version.json").write_text(json.dumps(PROOF))
    body = json.dumps(RESPONSE).encode() + b"\n"
    monkeypatch.setattr(sys, "argv", ["browser_identity", "online", "before", str(tmp_path)])
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(body + suffix)))
    receipt = tmp_path / "before.json"
    if suffix in (b"\n200\nno-store", b"\n200\nPrivate, No-Store"):
        identity.main()
        assert json.loads(receipt.read_text())["scope"] == "online"
        monkeypatch.setattr(sys, "argv", ["browser_identity", "online", "after", str(tmp_path)])
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(body + suffix)))
        identity.main()
        assert receipt.read_bytes() == (tmp_path / "after.json").read_bytes()
    else:
        with pytest.raises(SystemExit) as error:
            identity.main()
        assert error.value.code == 1 and not receipt.exists()
    assert "no-store" not in repr(capsys.readouterr())


def test_online_only_accepts_public_version_fields():
    body = json.dumps(dict(RESPONSE, extra="unexpected"))
    with pytest.raises(ValueError):
        identity.check(body, PROOF, HEAD, TREE, "1.0", HEAD, "online")
