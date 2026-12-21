"""Release identity never guesses a SHA or leaks unvalidated inputs."""
import os
import sys
import types
import unittest
from unittest.mock import patch

from release_identity import deployment_commit, resolve_release_commit

SHA = "a1" * 20
OTHER = "b2" * 20


class TestReleaseIdentity(unittest.TestCase):
    def test_native_and_packaged_in_agreement(self):
        self.assertEqual(resolve_release_commit(SHA.upper(), SHA), SHA)

    def test_native_only(self):
        self.assertEqual(resolve_release_commit(SHA, ""), SHA)

    def test_packaged_only(self):
        self.assertEqual(resolve_release_commit("", SHA), SHA)

    def test_no_identity(self):
        self.assertEqual(resolve_release_commit("", ""), "")

    def test_mismatched_identity(self):
        self.assertEqual(resolve_release_commit(SHA, OTHER), "")

    def test_malformed_identity_fails_closed_even_with_valid_peer(self):
        for bad in ("short", "z" * 40, SHA + "\n", " " + SHA, None, 42):
            with self.subTest(bad=bad):
                self.assertEqual(resolve_release_commit(bad, SHA), "")
                self.assertEqual(resolve_release_commit(SHA, bad), "")

    def test_file_upload_runtime_without_native_environment(self):
        artifact = types.ModuleType("_hdvia_build_identity")
        artifact.COMMIT_SHA = SHA
        with patch.dict(sys.modules, {"_hdvia_build_identity": artifact}), patch.dict(
            os.environ, {"VERCEL_GIT_COMMIT_SHA": ""}
        ):
            self.assertEqual(deployment_commit(), SHA)

    def test_missing_artifact_supports_native_only(self):
        with patch.dict(sys.modules, {"_hdvia_build_identity": None}), patch.dict(
            os.environ, {"VERCEL_GIT_COMMIT_SHA": SHA}
        ):
            self.assertEqual(deployment_commit(), SHA)

    def test_artifact_missing_constant_fails_closed(self):
        artifact = types.ModuleType("_hdvia_build_identity")
        with patch.dict(sys.modules, {"_hdvia_build_identity": artifact}), patch.dict(
            os.environ, {"VERCEL_GIT_COMMIT_SHA": SHA}
        ):
            self.assertEqual(deployment_commit(), "")

    def test_conflicting_runtime_identity_fails_closed(self):
        artifact = types.ModuleType("_hdvia_build_identity")
        artifact.COMMIT_SHA = OTHER
        with patch.dict(sys.modules, {"_hdvia_build_identity": artifact}), patch.dict(
            os.environ, {"VERCEL_GIT_COMMIT_SHA": SHA}
        ):
            self.assertEqual(deployment_commit(), "")

class TestVersionEndpoint(unittest.TestCase):
    def test_version_route_only_returns_public_validated_fields(self):
        from app import app
        artifact = types.ModuleType("_hdvia_build_identity")
        artifact.COMMIT_SHA = SHA
        with patch.dict(sys.modules, {"_hdvia_build_identity": artifact}), patch.dict(
            os.environ, {"VERCEL_GIT_COMMIT_SHA": "", "HDVIA_QA_CANARY": "not-public"}
        ):
            response = app.test_client().get("/__version")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.get_json(), {
                "service": "HDVIA", "version": "HDVIA 1.0.0", "commit": SHA
            })
        with patch.dict(sys.modules, {"_hdvia_build_identity": artifact}), patch.dict(
            os.environ, {"VERCEL_GIT_COMMIT_SHA": OTHER}
        ):
            response = app.test_client().get("/__version")
            self.assertEqual(response.get_json()["commit"], "")


if __name__ == "__main__":
    unittest.main()
