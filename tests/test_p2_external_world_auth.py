from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as hdvia_app

def test_external_world_mutations_require_admin_session():
    assert hdvia_app.app.view_functions["external_world_provider_connect"].__name__ == "w"
    assert hdvia_app.app.view_functions["external_world_provider_disconnect"].__name__ == "w"
    assert hdvia_app.app.view_functions["external_world_pull"].__name__ == "w"
    assert hdvia_app.app.view_functions["external_world_push"].__name__ == "w"

def test_external_world_agent_and_ai_require_open_api_auth():
    assert hdvia_app.app.view_functions["external_world_ai_orchestrate"].__name__ == "w"
    assert hdvia_app.app.view_functions["external_world_agent_execute"].__name__ == "w"
