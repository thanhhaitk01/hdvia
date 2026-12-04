import json

from ai_gateway import AIProvider, AIGateway


class _Headers:
    def get_content_type(self):
        return "image/jpeg"


class _Response:
    def __init__(self, body, headers=None):
        self.body = body
        self.headers = headers or _Headers()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, *_args):
        return self.body


def test_gemini_image_fetch_uses_identifying_user_agent(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("HDVIA_API_USER_AGENT", "HDVIA-test/1.0 (+https://hdvia.vn)")
    analysis = {
        "match_score": 96, "verdict": "MATCH",
        "observed_subjects": ["Huế Imperial City"],
        "location_cues": ["Hue, Vietnam"],
        "contradictions": [], "explanation": "Visual content matches.",
    }
    requests = []

    def fake_urlopen(request, timeout=30):
        requests.append(request)
        if request.full_url.startswith("https://images.example.test/"):
            assert request.get_header("User-agent") == "HDVIA-test/1.0 (+https://hdvia.vn)"
            return _Response(b"fake-image-bytes")
        assert "generativelanguage.googleapis.com" in request.full_url
        return _Response(json.dumps({
            "candidates": [{"content": {"parts": [{"text": json.dumps(analysis)}]}}]
        }).encode("utf-8"))

    monkeypatch.setattr("ai_gateway.urllib.request.urlopen", fake_urlopen)
    provider = AIProvider(
        "gemini", "https://generativelanguage.googleapis.com/v1beta",
        "GEMINI_API_KEY", "HDVIA_GEMINI_MODEL", "gemini-3.8-flash", enabled=True,
    )
    result = provider.analyze_image(
        "https://images.example.test/hue.jpg", entity_name="Huế",
    )
    assert result["ok"] is True
    assert result["analysis"]["verdict"] == "MATCH"
    assert len(requests) == 2


def test_ai_gateway_preserves_safe_provider_http_diagnostics(monkeypatch):
    provider = AIProvider(
        "gemini", "https://generativelanguage.googleapis.com/v1beta",
        "GEMINI_API_KEY", "HDVIA_GEMINI_MODEL", "gemini-3.8-flash", enabled=True,
    )
    monkeypatch.setattr(provider, "analyze_image", lambda *_args, **_kwargs: {
        "ok": False, "status": "HTTP_ERROR", "http_status": 403,
    })
    result = AIGateway([provider]).verify_image(
        "https://images.example.test/hue.jpg", entity_name="Huế",
    )
    assert result["ok"] is False
    assert result["attempts"] == [{
        "provider": "gemini", "ok": False,
        "status": "HTTP_ERROR", "http_status": 403,
    }]
