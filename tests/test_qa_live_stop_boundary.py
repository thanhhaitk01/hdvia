"""Structural regression for QA-only workflow admission; no Actions execution."""
from pathlib import Path
import re
from unittest.mock import Mock
import pytest

ROOT = Path(__file__).resolve().parents[1] / ".github/workflows"
STOP = "vars.HDVIA_AUTOMATION_STOP == '0'"
NORMALIZED = "${{ vars.HDVIA_AUTOMATION_STOP == '0' && '0' || '1' }}"


def job_guard(name, job):
    source = (ROOT / name).read_text()
    block = re.search(rf"^  {re.escape(job)}:\n((?:    .*\n|\n)+)", source, re.M).group(1)
    match = re.search(r"^    if: >-\n((?:      .*\n)+)", block, re.M)
    assert match, f"{name}:{job} missing admission guard"
    return " ".join(match.group(1).split())


@pytest.mark.parametrize("job", ["pilot", "restore_previous_handoff", "advisory_quota_postgres"])
def test_search_pilot_scope_and_stop(job):
    assert job_guard("hdvia-search-pilot-qa.yml", job) == (
        "github.repository == 'thanhhaitk01/hdvia' && " + STOP +
        " && ((github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository && "
        "github.event.pull_request.head.ref == 'qa/issue-59-release-gate') || "
        "(github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/qa/issue-59-release-gate'))"
    )


def test_provider_smoke_scope_and_stop():
    assert job_guard("hdvia-public-provider-smoke.yml", "public-provider-smoke") == (
        "github.repository == 'thanhhaitk01/hdvia' && github.event_name == 'pull_request' && "
        "github.event.pull_request.head.repo.full_name == github.repository && "
        "github.head_ref == 'qa/issue-59-release-gate' && " + STOP
    )


def test_legacy_qa_variable_mapping_fails_closed():
    text = (ROOT / "hdvia-continuous-self-qa.yml").read_text()
    assert "vars.HDVIA_AUTOMATION_STOP != '1'" not in text
    assert "vars.HDVIA_AUTOMATION_STOP || '0'" not in text
    values = re.findall(r"^\s*HDVIA_AUTOMATION_STOP: (\$\{\{ vars\.HDVIA_AUTOMATION_STOP.*\}\})$", text, re.M)
    assert len(values) == 24
    assert values.count(NORMALIZED) == 23
    assert values.count("${{ vars.HDVIA_AUTOMATION_STOP }}") == 1
    assert STOP in job_guard("hdvia-continuous-self-qa.yml", "unified-preview-worker")
    assert "github.ref == 'refs/heads/qa/issue-59-release-gate'" in job_guard("hdvia-continuous-self-qa.yml", "unified-preview-worker")


@pytest.mark.parametrize("failed_index", range(9))
def test_each_unacceptable_worker_privilege_is_denied(failed_index):
    from qa.preview_unified_preflight import worker_permissions
    conn = Mock()
    grants = [True] * 9
    grants[failed_index] = False
    conn.execute.return_value.fetchone.return_value = tuple(grants)
    report = worker_permissions(conn)
    assert report["worker_permissions_pass"] is False
    assert sum(v is False for k, v in report.items() if k != "worker_permissions_pass") == 1
