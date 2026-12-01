from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as hdvia_app


def test_data_core_rejects_invalid_ids():
    client = hdvia_app.app.test_client()
    r = client.get("/api/v1/data-core/context/bad%20id")
    assert r.status_code == 400
    r = client.get("/api/v1/data-core/context/destination/bad%20id")
    assert r.status_code == 400


def test_data_core_context_queries_are_bounded():
    src = Path(ROOT / "app.py").read_text(encoding="utf-8")
    assert "payload_json LIKE ?" in src
    assert "LIMIT 500" in src
