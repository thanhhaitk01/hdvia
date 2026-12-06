

import pytest
import json
from pathlib import Path

@pytest.fixture
def verified_catalog_graph(tmp_path, monkeypatch):
    import data_core
    path=Path(data_core.COMMUNE_CATALOG)
    catalog=json.loads(path.read_text(encoding="utf-8"))
    # Synthetic authorization for exercising the success path only.
    # This does NOT attest that the real catalog is verified.
    catalog["verification_status"]="OFFICIAL_VERIFIED"
    local=tmp_path/"verified-fixture.json"
    local.write_text(json.dumps(catalog,ensure_ascii=False),encoding="utf-8")
    monkeypatch.setattr(data_core,"COMMUNE_CATALOG",str(local))
    return data_core.seed()
