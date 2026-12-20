"""CI wiring for the unprivileged advisory controller contracts. No network/DB."""
from pathlib import Path
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize("script", ["ci_candidate_controller.test.cjs", "ci_worker_review_contract.test.cjs"])
def test_ci_controller_contracts(script):
    result = subprocess.run(["node", str(ROOT / "qa" / script)], cwd=ROOT, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert "fixture tests passed" in result.stdout
