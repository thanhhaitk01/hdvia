"""Private intelligence endpoints are distinct from public travel results."""
import pytest
from unittest.mock import patch
import app as hd

INTERNAL = [["GET","/api/hdvia/intelligence/health"],["POST","/api/hdvia/intelligence/learning-loop"],["POST","/api/hdvia/intelligence/capability"],["POST","/api/hdvia/intelligence/entity-context"],["POST","/api/hdvia/intelligence/relationships"],["POST","/api/hdvia/intelligence/analyze"],["POST","/api/hdvia/intelligence/unified"]]

@pytest.mark.parametrize("method,path", INTERNAL)
def test_diagnostics_require_authentication(method,path):
    with patch.object(hd,"current_user",return_value=None):
        with hd.app.test_client() as client:
            response=client.open(path,method=method,json={} if method=="POST" else None)
            assert response.status_code==403

@pytest.mark.parametrize("method,path", INTERNAL)
def test_traveler_cannot_access_diagnostics(method,path):
    with patch.object(hd,"current_user",return_value={"id":1}), patch.object(hd,"effective_role",return_value="TRAVELER"):
        with hd.app.test_client() as client:
            response=client.open(path,method=method,json={} if method=="POST" else None)
            assert response.status_code==403

def test_public_health_remains_available():
    with patch.object(hd,"current_user",return_value=None):
        with hd.app.test_client() as client:
            response=client.get("/api/v1/public-api/health")
            assert response.status_code==200
            assert response.get_json()["ok"] is True
