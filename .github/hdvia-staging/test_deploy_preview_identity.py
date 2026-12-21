"""Local controller-only safeguards; no network or credentials."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import deploy_preview as d


class ControllerIdentity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git","init","-q",str(self.root)],check=True)
        for name in ("app.py","requirements.txt","vercel.json","release_identity.py",".vercelignore"):
            (self.root/name).write_text("fixture")
        subprocess.run(["git","-C",str(self.root),"add","."],check=True)

    def test_artifact_deterministic_and_public_only(self):
        content = d.identity_bytes()
        self.assertEqual(content, ("COMMIT_SHA = " + repr(d.SHA) + "\n").encode("ascii"))
        namespace = {}
        exec(content, namespace)
        self.assertEqual(namespace["COMMIT_SHA"], d.SHA)

    def test_file_manifest_includes_exactly_one_identity_and_preserves_checkout(self):
        files, blob = d.source_files(self.root)
        generated = [entry for entry in files if entry["file"] == d.IDENTITY_FILE]
        self.assertEqual(len(generated), 1)
        raw = d.identity_bytes()
        self.assertEqual(generated[0], {"file":d.IDENTITY_FILE,"size":len(raw),"sha":hashlib.sha1(raw).hexdigest()})
        self.assertEqual(blob[generated[0]["sha"]], raw)
        self.assertFalse((self.root/d.IDENTITY_FILE).exists())

    def test_collision_refused_even_for_tracked_excluded_file(self):
        (self.root/d.IDENTITY_FILE).write_text("untrusted")
        subprocess.run(["git","-C",str(self.root),"add",d.IDENTITY_FILE],check=True)
        (self.root/".vercelignore").write_text(d.IDENTITY_FILE)
        with self.assertRaises(d.Hold):
            d.source_files(self.root)

    def test_untracked_artifact_refused(self):
        (self.root/d.IDENTITY_FILE).write_text("untrusted")
        with self.assertRaises(d.Hold):
            d.source_files(self.root)

    def test_identity_module_required_in_manifest(self):
        subprocess.run(["git","-C",str(self.root),"rm","--cached","-f","release_identity.py"],check=True,stdout=subprocess.DEVNULL)
        with self.assertRaises(d.Hold):
            d.source_files(self.root)

    def test_invalid_pin_refused(self):
        with patch.object(d,"SHA","not-a-commit"):
            with self.assertRaises(d.Hold):
                d.identity_bytes()

    def test_preview_payload_never_promotes(self):
        with patch.dict(os.environ,{"GITHUB_RUN_ID":"123"}):
            payload=d.preview_payload([])
            self.assertEqual(payload["env"],{"HDVIA_SELF_DELETE_ACCOUNT_IP":"1"})
            self.assertEqual(payload["meta"]["hdviaAccountIPPolicy"],"omit-v1")
            self.assertNotIn("build",payload)
            self.assertNotIn("target",payload)
            self.assertNotIn("gitSource",payload)
            self.assertNotIn("alias",payload)
            self.assertEqual(payload["gitMetadata"]["commitSha"],d.SHA)
            self.assertEqual(payload["meta"]["hdviaCandidateTree"],d.TREE)
            self.assertEqual(payload["meta"]["hdviaMapAdmission"],"NONE_STOPPED")
            self.assertEqual(payload["meta"]["hdviaIdentityArtifactSHA1"],hashlib.sha1(d.identity_bytes()).hexdigest())

    def test_receipt_refuses_wrong_artifact_digest_and_production(self):
        with patch.dict(os.environ,{"GITHUB_RUN_ID":"123"}):
            meta=d.preview_payload([])["meta"]
            response={"id":"dpl_fixture","projectId":d.PROJECT,"target":"preview","meta":meta}
            d.verify_deployment(response,"dpl_fixture")
            with self.assertRaises(d.Hold):
                d.verify_deployment({**response,"meta":{**meta,"hdviaAccountIPPolicy":"other"}},"dpl_fixture")
            with self.assertRaises(d.Hold):
                d.verify_deployment({**response,"target":"production"},"dpl_fixture")
            with self.assertRaises(d.Hold):
                d.verify_deployment({**response,"meta":{**meta,"hdviaIdentityArtifactSHA1":"bad"}},"dpl_fixture")

    def test_tracked_map_refused_even_if_excluded(self):
        release=self.root/d.MAP_RELEASE_DIR
        release.mkdir(parents=True)
        (release/"private-vector-v1.sqlite").write_bytes(b"reference only")
        (self.root/".vercelignore").write_text("*.sqlite\n")
        subprocess.run(["git","-C",str(self.root),"add",str(release)],check=True)
        with self.assertRaises(d.Hold):
            d.source_files(self.root)

    def test_ignored_untracked_map_refused(self):
        release=self.root/d.MAP_RELEASE_DIR
        release.mkdir(parents=True)
        (release/"basemap-v1.json").write_text("{}")
        (self.root/".vercelignore").write_text("data/maps/releases/\n")
        with self.assertRaises(d.Hold):
            d.source_files(self.root)

    def test_dangling_map_symlink_refused(self):
        release=self.root/d.MAP_RELEASE_DIR
        release.parent.mkdir(parents=True)
        release.symlink_to(self.root/"missing")
        with self.assertRaises(d.Hold):
            d.source_files(self.root)

    def test_map_ancestor_symlink_refused(self):
        (self.root/"data").symlink_to(self.root/"missing")
        with self.assertRaises(d.Hold):
            d.source_files(self.root)

    def test_wrong_checkout_and_dirty_checkout_refused(self):
        with patch.object(d,"admit_request"):
            with patch.object(d,"git",return_value=b"wrong\nwrong\n"):
                with self.assertRaises(d.Hold):
                    d.admit(self.root)
            with patch.object(d,"git",side_effect=[f"{d.SHA}\n{d.TREE}\n".encode(),b" M app.py\n"]):
                with self.assertRaises(d.Hold):
                    d.admit(self.root)

    def test_repo_stop_and_exact_request_required(self):
        event=self.root/"event.json"
        event.write_text(json.dumps({"head_commit":{"id":"fixture","message":d.REQUEST_MESSAGE}}))
        with patch.dict(os.environ,{"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
            "GITHUB_RUN_ATTEMPT":"1","GITHUB_EVENT_NAME":"push","GITHUB_REF":d.REF,"GITHUB_SHA":"fixture","GITHUB_EVENT_PATH":str(event),"HDVIA_REPOSITORY_STOP":"1"}):
            d.admit_request(d.REQUEST_MESSAGE)
            with patch.dict(os.environ,{"GITHUB_RUN_ATTEMPT":"2"}):
                with self.assertRaises(d.Hold):
                    d.admit_request(d.REQUEST_MESSAGE)
            with self.assertRaises(d.Hold):
                d.admit_request("not the exact command")
            with patch.dict(os.environ,{"HDVIA_REPOSITORY_STOP":"0"}):
                with self.assertRaises(d.Hold):
                    d.admit_request(d.REQUEST_MESSAGE)




class UploadGuard(unittest.TestCase):
    def call(self, errors, method="POST", path="/v2/files"):
        with patch.object(d,"build_opener") as opener, patch.object(d.time,"sleep") as sleep:
            self.request=opener.return_value.open
            self.sleep=sleep
            self.request.side_effect=errors
            return d.vercel_api("fixture",method,path,payload=b"demo" if path=="/v2/files" else {},
                                digest=hashlib.sha1(b"demo").hexdigest() if path=="/v2/files" else None)

    def read_only(self, errors):
        with patch.object(d, "build_opener") as opener, patch.object(d.time, "sleep") as sleep:
            self.request = opener.return_value.open
            self.sleep = sleep
            self.request.side_effect = errors
            return d.vercel_api("fixture", "GET", "/v1/projects/fixture/env/fixture")

    def test_read_recovers_same_request(self):
        from unittest.mock import MagicMock
        ok = MagicMock()
        ok.__enter__.return_value.read.return_value = b'{"ok":true}'
        self.assertEqual(self.read_only([ConnectionResetError(), d.URLError(TimeoutError()), ok]), {"ok": True})
        self.assertEqual(self.request.call_count, 3)
        self.assertEqual([x.args[0] for x in self.sleep.call_args_list], [2,4])
        requests = [x.args[0] for x in self.request.call_args_list]
        self.assertTrue(all(r is requests[0] and r.method == "GET" and r.data is None for r in requests))

    def test_read_limit(self):
        with self.assertRaises(d.Hold):
            self.read_only([d.URLError(ConnectionResetError())]*3)
        self.assertEqual(self.request.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_read_http_errors_and_tls_are_final(self):
        import ssl
        errors = [d.HTTPError("fixture",code,"error",{},None) for code in (401,403,429,500)]
        for exc in [*errors, ssl.SSLError(), d.URLError(ssl.SSLError()), PermissionError()]:
            with self.assertRaises(d.Hold):
                self.read_only([exc])
            self.assertEqual(self.request.call_count,1)
            self.sleep.assert_not_called()

    def test_get_with_body_is_not_replayed(self):
        with self.assertRaises(d.Hold):
            self.call([ConnectionResetError()], method="GET",path="/v1/projects/fixture")
        self.assertEqual(self.request.call_count,1)
        self.sleep.assert_not_called()

    def test_never_replay_creation_on_reset(self):
        for exc in (ConnectionResetError(), d.URLError(TimeoutError()), BrokenPipeError()):
            with self.assertRaises(d.Hold):
                self.call([exc], path="/v13/deployments")
            self.assertEqual(self.request.call_count,1)
            self.sleep.assert_not_called()

    def test_upload_recovers_identical_bytes(self):
        from unittest.mock import MagicMock
        ok=MagicMock()
        ok.__enter__.return_value.status=200
        self.call([TimeoutError(),d.URLError(ConnectionResetError()),ok])
        self.assertEqual(self.request.call_count,3)
        self.assertEqual(self.sleep.call_count,2)
        self.assertEqual([x.args[0].data for x in self.request.call_args_list],[b"demo"]*3)

    def test_stops_after_three_attempts(self):
        with self.assertRaises(d.Hold): self.call([TimeoutError()]*3)
        self.assertEqual(self.request.call_count,3)

    def test_no_repeat_create(self):
        with self.assertRaises(d.Hold): self.call([TimeoutError()],path="/v13/deployments")
        self.assertEqual(self.request.call_count,1)

    def test_http_errors_not_retried(self):
        for status in (400,401,403,429,500):
            with self.assertRaises(d.Hold): self.call([d.HTTPError("fixture",status,"error",{},None)])
            self.assertEqual(self.request.call_count,1)

    def test_tls_not_retried(self):
        import ssl
        with self.assertRaises(d.Hold): self.call([d.URLError(ssl.SSLError())])
        self.assertEqual(self.request.call_count,1)

    def test_bad_digest_refused(self):
        with patch.object(d,'build_opener') as opener:
            with self.assertRaises(d.Hold):
                d.vercel_api("fixture","POST","/v2/files",payload=b"demo",digest="0"*40)
            opener.assert_not_called()

class PreviewAccountScope(unittest.TestCase):
    def test_project_flag_cannot_override_or_outlive_deployment(self):
        with patch.object(d,"verify_project_identity"):
            with self.assertRaisesRegex(d.Hold, "scoped to the single Preview"):
                d.verify_project({},[{"key":"HDVIA_SELF_DELETE_ACCOUNT_IP","type":"plain","target":["preview"],"value":"1"}])
    def test_exact_approved_candidate(self):
        self.assertEqual(d.SHA,"cf3d3cac9de86c519e32fd8c1823989c2bc7b3e4")
        self.assertEqual(d.TREE,"63b3affa195e8b8bddc84bd5d0c4976517a13496")
        self.assertEqual(d.CANDIDATE_BRANCH,"codex/hdvia-1-0-operational-readiness")
        self.assertEqual(d.PROJECT_NAME,"hdvia-1-0-staging")

if __name__ == "__main__":
    unittest.main()
