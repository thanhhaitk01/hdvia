"""Current public API contracts: exercise behavior without provider calls."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import app as hdvia_app

ROOT = Path(__file__).resolve().parents[1]


class PublicAPIContractTests(TestCase):
    def test_health_matches_release_and_public_health_is_coarse(self):
        expected = "HDVIA " + (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        with hdvia_app.app.test_request_context("/"):
            self.assertEqual(hdvia_app.health().get_json()["version"], expected)
            health = hdvia_app.public_api_health().get_json()
            self.assertEqual(set(health), {"ok", "service", "time"})
            self.assertIs(health["ok"], True)

    def test_connectivity_is_admin_only_and_invokes_probe(self):
        for role in (None, "USER", "ADMIN", "SUPER_ADMIN"):
            with self.subTest(role=role), hdvia_app.app.test_request_context(
                    "/api/v1/public-api/connectivity?place=Hội+An&lat=15.88&lon=108.33"):
                with patch.object(hdvia_app, "current_user", return_value={"role": role} if role else None), \
                     patch.object(hdvia_app, "effective_role", return_value=role), \
                     patch.object(hdvia_app.OPEN_API_ADAPTER, "probe_connectivity",
                                  return_value={"ok": True, "providers": []}) as probe:
                    response = hdvia_app.public_api_connectivity()
                    if role in ("ADMIN", "SUPER_ADMIN"):
                        self.assertEqual(response.get_json(), {"ok": True, "providers": []})
                        probe.assert_called_once_with("Hội An", 15.88, 108.33)
                    else:
                        self.assertEqual(response[1], 403)
                        probe.assert_not_called()

    def test_connectivity_probe_covers_existing_live_groups(self):
        src = (ROOT / "api_adapters.py").read_text(encoding="utf-8")
        for provider in ("weather", "geocoding", "routing", "air_quality", "marine",
                         "osm", "wikipedia", "wikidata", "sun"):
            self.assertIn(f'"{provider}": lambda', src)
        self.assertIn("probe_connectivity", src)

    def test_image_requires_name_before_provider_access(self):
        with hdvia_app.app.test_request_context("/api/v1/place-image"), \
             patch.object(hdvia_app, "EntityResolver") as entity, \
             patch.object(hdvia_app, "VerifiedImageResolver") as image:
            response, status = hdvia_app.place_image_api()
            self.assertEqual(status, 400)
            self.assertIs(response.get_json()["ok"], False)
            entity.assert_not_called()
            image.assert_not_called()

    def test_image_failure_is_observable_and_private(self):
        url = "/api/v1/place-image?name=Hội+An&lat=15.88&lon=108.33"
        with hdvia_app.app.test_request_context(url), \
             patch.object(hdvia_app, "EntityResolver") as entity, \
             patch.object(hdvia_app, "VerifiedImageResolver") as image:
            entity.return_value.resolve.return_value = {"canonical_name": "Hội An"}
            resolver = image.return_value.resolve
            resolver.side_effect = RuntimeError("PRIVATE_PROVIDER_DETAIL")
            response, status = hdvia_app.place_image_api()
            payload = response.get_json()
            self.assertEqual(status, 502)
            self.assertIs(payload["ok"], False)
            self.assertIsNone(payload["image_url"])
            self.assertTrue(payload["message"])
            self.assertNotIn("PRIVATE_PROVIDER_DETAIL", response.get_data(as_text=True))
            resolver.side_effect = None
            resolver.return_value = {"ok": False, "name": "Hội An", "image_url": None,
                                     "evidence": "PRIVATE_EVIDENCE"}
            response, status = hdvia_app.place_image_api()
            self.assertEqual(status, 404)
            self.assertIs(response.get_json()["ok"], False)
            self.assertIsNone(response.get_json()["image_url"])
            self.assertNotIn("PRIVATE_EVIDENCE", response.get_data(as_text=True))

    def test_image_success_preserves_license_without_internal_details(self):
        url = "/api/v1/place-image?name=Hội+An&lat=15.88&lon=108.33"
        with hdvia_app.app.test_request_context(url), \
             patch.object(hdvia_app, "EntityResolver") as entity, \
             patch.object(hdvia_app, "VerifiedImageResolver") as image:
            entity.return_value.resolve.return_value = {"canonical_name": "Hội An", "confidence": "HIGH"}
            image.return_value.resolve.return_value = {
                "ok": True, "name": "Hội An", "image_url": "https://example.invalid/image.jpg",
                "source": "commons_search", "source_url": "https://example.invalid/source",
                "artist": "QA fixture creator",
                "provenance": {"license": "CC BY-SA 4.0", "retrieved_at": "2026-12-10",
                               "internal": "PRIVATE_PROVENANCE"},
                "evidence": "PRIVATE_EVIDENCE", "resolver_version": "PRIVATE_VERSION"}
            response = hdvia_app.place_image_api()
            data = response.get_json()
            self.assertEqual(response.status_code, 200)
            self.assertIs(data["ok"], True)
            self.assertEqual(data["image_url"], "https://example.invalid/image.jpg")
            self.assertEqual(data["source_url"], "https://example.invalid/source")
            self.assertEqual(data["provenance"]["license"], "CC BY-SA 4.0")
            self.assertNotIn("PRIVATE_", response.get_data(as_text=True))
