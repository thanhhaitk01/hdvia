"""Regression guards for keeping source operations metadata out of public responses."""
import ast
import os
import unittest
from unittest.mock import patch
from pathlib import Path

import app as hdvia_app


ROOT = Path(__file__).resolve().parents[1]


def _function(tree, name):
    return next(node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name)


class PublicSourceConfidentialityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app_source = (ROOT / "app.py").read_text(encoding="utf-8")
        cls.app_tree = ast.parse(cls.app_source)
        cls.orchestrator_source = (ROOT / "intelligence_orchestrator.py").read_text(encoding="utf-8")
        cls.orchestrator_tree = ast.parse(cls.orchestrator_source)

    def test_public_source_endpoints_do_not_call_internal_registry(self):
        for name in ("public_api_catalog", "public_api_sources", "public_api_sources_status"):
            node = _function(self.app_tree, name)
            calls = {n.func.id for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            self.assertNotIn("list_registered_sources", calls, name)
            self.assertNotIn("source_registry_status", calls, name)

    def test_public_health_does_not_return_adapter_configuration(self):
        node = _function(self.app_tree, "public_api_health")
        source = ast.get_source_segment(self.app_source, node)
        self.assertNotIn("OPEN_API_ADAPTER.status", source)

    def test_live_connectivity_probe_is_admin_only(self):
        node = _function(self.app_tree, "public_api_connectivity")
        decorators = [ast.unparse(d) for d in node.decorator_list]
        self.assertTrue(any(isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "role_required" and [ast.literal_eval(a) for a in d.args] == ["ADMIN", "SUPER_ADMIN"] for d in node.decorator_list))
        source = ast.get_source_segment(self.app_source, node)
        self.assertIn("probe_connectivity", source)

    def test_query_planning_payload_excludes_internal_source_operations(self):
        node = _function(self.orchestrator_tree, "plan_user_query")
        source = ast.get_source_segment(self.orchestrator_source, node)
        for internal_field in ('"source_registry"', '"source_discovery"', '"source_expansion"'):
            self.assertNotIn(internal_field, source)

    def test_external_world_operations_are_admin_only(self):
        protected = (
            "external_world_status", "external_world_provider_connect",
            "external_world_provider_disconnect", "external_world_agent_audit",
            "external_world_pull", "external_world_push",
            "external_world_ai_orchestrate", "external_world_agent_execute",
        )
        command_guard = _function(self.app_tree, "external_world_command")
        wrapper = next(n for n in command_guard.body if isinstance(n, ast.FunctionDef))
        self.assertIn("role_required('ADMIN', 'SUPER_ADMIN')", [ast.unparse(d) for d in wrapper.decorator_list])
        for name in protected:
            node = _function(self.app_tree, name)
            decorators = [ast.unparse(d) for d in node.decorator_list]
            self.assertIn("role_required('ADMIN', 'SUPER_ADMIN')" if name in {
                "external_world_status", "external_world_agent_audit"
            } else "external_world_command", decorators, name)

    def test_journey_failures_return_generic_messages(self):
        journey_helper = _function(self.app_tree, "_safe_journey_analyze")
        helper_source = ast.get_source_segment(self.app_source, journey_helper)
        self.assertNotIn("type(exc).__name__", helper_source)
        self.assertNotIn("f\"Journey analysis failed", helper_source)
        journey_route = _function(self.app_tree, "journey")
        route_source = ast.get_source_segment(self.app_source, journey_route)
        self.assertNotIn("type(exc).__name__", route_source)
        self.assertNotIn("f\"Không thể hoàn tất phân tích hành trình:", route_source)
        self.assertNotIn("f\"Phân tích thành công nhưng chưa lưu được lịch sử:", route_source)

    def test_public_enrichment_errors_do_not_return_exception_details(self):
        for name in ("knowledge_enrich_api", "place_image_api"):
            node = _function(self.app_tree, name)
            source = ast.get_source_segment(self.app_source, node)
            self.assertNotIn("str(exc)", source, name)
            self.assertNotIn('"detail"', source, name)


    def test_public_knowledge_enrichment_uses_allowlisted_profile(self):
        route = _function(self.app_tree, "knowledge_enrich_api")
        route_source = ast.get_source_segment(self.app_source, route)
        self.assertIn("_public_knowledge_profile", route_source)
        helper = _function(self.app_tree, "_public_knowledge_profile")
        helper_source = ast.get_source_segment(self.app_source, helper)
        for internal_field in ('"entity_resolution"', '"related_entities"', '"web_sources"',
                               '"source_assessments"', '"domains_researched"', '"acquirer_version"'):
            self.assertNotIn(internal_field, helper_source)

    def test_public_image_payload_strips_resolution_internals(self):
        route = _function(self.app_tree, "place_image_api")
        route_source = ast.get_source_segment(self.app_source, route)
        self.assertIn("_public_image_payload", route_source)
        helper = _function(self.app_tree, "_public_image_payload")
        helper_source = ast.get_source_segment(self.app_source, helper)
        for internal_field in ('"entity_id"', '"evidence"', '"visual_verification"',
                               '"resolver_version"', '"candidates_considered"'):
            self.assertNotIn(internal_field, helper_source)
        self.assertIn('"license"', helper_source)
        self.assertIn('"source_url"', helper_source)


    def test_public_provider_routes_sanitize_operational_envelopes(self):
        for name in ("public_api_weather", "public_api_geocode", "public_api_air_quality",
                     "public_api_marine", "public_api_search_place", "public_api_route",
                     "public_api_sun", "public_api_osm", "public_api_opentripmap_places",
                     "public_api_opentripmap_details", "public_api_wikipedia",
                     "public_api_wikidata", "public_api_country"):
            node = _function(self.app_tree, name)
            source = ast.get_source_segment(self.app_source, node)
            self.assertIn("_public_provider_result", source, name)

    def test_destination_enrichment_sanitizes_nested_provider_payloads(self):
        node = _function(self.app_tree, "public_api_destination_enrich")
        source = ast.get_source_segment(self.app_source, node)
        self.assertIn("_public_destination_enrichment", source)
        helper = _function(self.app_tree, "_public_provider_result")
        helper_source = ast.get_source_segment(self.app_source, helper)
        for operational_field in ('"provider"', '"status_code"', '"latency_ms"',
                                  '"attempts"', '"error_type"', '"disabled"'):
            self.assertNotIn(operational_field, helper_source)
        nested = _function(self.app_tree, "_public_destination_enrichment")
        nested_source = ast.get_source_segment(self.app_source, nested)
        self.assertIn("_public_provider_result", nested_source)

    def test_public_build_info_hides_deployment_topology(self):
        node = _function(self.app_tree, "build_info")
        source = ast.get_source_segment(self.app_source, node)
        for internal_field in ('"python_entrypoint"', '"deployment_mode"', '"phases"', '"modules"'):
            self.assertNotIn(internal_field, source)

    def test_public_capability_catalog_contains_no_provider_endpoints(self):
        node = next(n for n in self.app_tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "_PUBLIC_DATA_CAPABILITIES" for t in n.targets))
        values = ast.literal_eval(node.value)
        serialized = repr(values).lower()
        for forbidden in ("https://", "api.", "provider", "credential", "token", "secret"):
            self.assertNotIn(forbidden, serialized)




class PublicRoleHTTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client = hdvia_app.app.test_client()

    def test_connectivity_denies_anonymous_and_regular_user(self):
        with patch.object(hdvia_app, "current_user", return_value=None):
            anonymous = self.client.get("/api/v1/public-api/connectivity")
        self.assertEqual(anonymous.status_code, 403)

        with patch.object(hdvia_app, "current_user", return_value={"id": 7, "role": "USER"}), \
             patch.object(hdvia_app, "effective_role", return_value="USER"):
            user = self.client.get("/api/v1/public-api/connectivity")
        self.assertEqual(user.status_code, 403)

    def test_connectivity_allows_admin_without_exposing_live_probe_in_test(self):
        with patch.object(hdvia_app, "current_user", return_value={"id": 1, "role": "ADMIN"}), \
             patch.object(hdvia_app, "effective_role", return_value="ADMIN"), \
             patch.object(hdvia_app.OPEN_API_ADAPTER, "probe_connectivity",
                          return_value={"ok": True, "providers": []}):
            response = self.client.get("/api/v1/public-api/connectivity")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"ok": True, "providers": []})

    def test_external_world_status_denies_user_and_allows_admin(self):
        with patch.object(hdvia_app, "current_user", return_value={"id": 7, "role": "USER"}), \
             patch.object(hdvia_app, "effective_role", return_value="USER"):
            denied = self.client.get("/api/v1/external-world/status")
        self.assertEqual(denied.status_code, 403)

        with patch.object(hdvia_app, "current_user", return_value={"id": 1, "role": "ADMIN"}), \
             patch.object(hdvia_app, "effective_role", return_value="ADMIN"), \
             patch.object(hdvia_app.external_world, "status", return_value={"providers": []}):
            allowed = self.client.get("/api/v1/external-world/status")
        self.assertEqual(allowed.status_code, 200)

    def test_external_connector_mutation_is_admin_only_and_stubbed(self):
        with patch.object(hdvia_app, "current_user", return_value={"id": 7, "role": "USER"}), \
             patch.object(hdvia_app, "effective_role", return_value="USER"):
            denied = self.client.post("/api/v1/external-world/provider/test/connect")
        self.assertEqual(denied.status_code, 403)

        with patch.object(hdvia_app, "current_user", return_value={"id": 1, "role": "ADMIN"}), \
             patch.object(hdvia_app, "effective_role", return_value="ADMIN"), \
             patch.object(hdvia_app.external_world, "connect",
                          return_value={"ok": True, "provider": "test"}) as connect:
            path = "/api/v1/external-world/provider/test/connect"
            with self.client.session_transaction() as session:
                session["csrf_token"] = "fixture-session-token"
            self.assertEqual(self.client.post(path).status_code, 400)
            headers = {"X-CSRF-Token": "fixture-session-token"}
            with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "1"}):
                self.assertEqual(self.client.post(path, headers=headers).status_code, 503)
            connect.assert_not_called()
            with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0"}):
                allowed = self.client.post(path, headers=headers)
        self.assertEqual(allowed.status_code, 200)
        connect.assert_called_once_with("test")

    def test_external_agent_policy_is_issued_by_server_only(self):
        path = "/api/v1/external-world/agent/execute"
        with self.client.session_transaction() as session:
            session["csrf_token"] = "fixture-session-token"
        headers = {"X-CSRF-Token": "fixture-session-token"}
        with patch.object(hdvia_app, "current_user", return_value={"id": 1, "role": "ADMIN"}), \
             patch.object(hdvia_app, "effective_role", return_value="ADMIN"), \
             patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0", "HDVIA_AGENT_LIVE_EXECUTION": "0",
                                     "HDVIA_AGENT_TOOL_GRANTS": '{"fixture.review":{"provider":"qa","resource":"/review"}}'}):
            self.assertEqual(self.client.post(path, headers=headers, json={
                "tool": "fixture.unlisted", "allowed_tools": ["fixture.unlisted"]
            }).status_code, 403)
            self.assertEqual(self.client.post(path, headers=headers, json={
                "tool": "fixture.review", "dry_run": "false"
            }).status_code, 400)
            self.assertEqual(self.client.post(path, headers=headers, json={
                "tool": "fixture.review", "provider": "qa", "resource": "/unlisted"
            }).status_code, 403)
            response = self.client.post(path, headers=headers, json={
                "tool": "fixture.review", "provider": "qa", "resource": "/review", "payload": {"note": "Tư liệu QA"}
            })
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.json["dry_run"], True)

    def test_html_policy_admits_only_authorized_inline_scripts(self):
        first = self.client.get("/dang-ky")
        second = self.client.get("/dang-ky")
        def script_policy(response):
            return next(part for part in response.headers["Content-Security-Policy"].split("; ")
                        if part.startswith("script-src "))
        policy = script_policy(first)
        self.assertNotIn("'unsafe-inline'", policy)
        token = policy.split("'nonce-", 1)[1].split("'", 1)[0]
        self.assertIn(f'<script nonce="{token}">', first.get_data(as_text=True))
        self.assertNotEqual(policy, script_policy(second))
        self.assertNotIn("'nonce-", script_policy(self.client.get("/doc-ngoai-tuyen")))

    def test_browser_navigation_gets_shared_denial_and_not_found_views(self):
        headers = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"}
        with patch.object(hdvia_app, "current_user", return_value=None):
            denied = self.client.get("/quan-tri", headers=headers)
            missing = self.client.get("/qa-missing-page", headers=headers)
            api_denied = self.client.get("/api/v1/external-world/status", headers=headers)
        self.assertEqual(denied.status_code, 403)
        self.assertIn("Bạn không có quyền truy cập trang này.", denied.get_data(as_text=True))
        self.assertEqual(missing.status_code, 404)
        self.assertIn("Không tìm thấy trang.", missing.get_data(as_text=True))
        self.assertEqual(api_denied.get_data(as_text=True), "403 Forbidden")

if __name__ == "__main__":
    unittest.main()
