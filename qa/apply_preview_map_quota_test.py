"""Secret-free rehearsal of direct runner guards and exact SQL postconditions."""
import json
import os
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psycopg
from qa.apply_preview_map_quota import (
    DATABASE,HOST,USER,SQL_PATH,Hold,target_params,verified_body,preflight,verify_objects,operational_category,TRUSTED_CA_FILE,trusted_ca_file,
)


class GuardTests(unittest.TestCase):
    def test_expected_direct_dsn(self):
        params=target_params(f"postgresql://{USER}:fixture-only@{HOST}/{DATABASE}?sslmode=require&channel_binding=require")
        self.assertEqual(params["host"],HOST)
        self.assertEqual(params["sslmode"],"verify-full")
        self.assertEqual(params["sslrootcert"],TRUSTED_CA_FILE)
        ca = Mock(spec=Path)
        ca.is_file.return_value = True
        ca.__str__ = Mock(return_value=TRUSTED_CA_FILE)
        with patch("qa.apply_preview_map_quota.Path", return_value=ca) as path:
            ca.stat.return_value = SimpleNamespace(st_uid=0, st_mode=0o100644, st_size=1)
            self.assertEqual(trusted_ca_file(), TRUSTED_CA_FILE)
            path.assert_called_once_with(TRUSTED_CA_FILE)
            for owner, mode, size in ((65534, 0o100644, 1), (0, 0o100664, 1), (0, 0o100644, 0)):
                ca.stat.return_value = SimpleNamespace(st_uid=owner, st_mode=mode, st_size=size)
                with self.assertRaises(Hold):
                    trusted_ca_file()
        self.assertEqual(params["gssencmode"],"disable")
        self.assertEqual(params["channel_binding"],"require")

    def test_unsafe_dsn_rejected(self):
        base=f"postgresql://{USER}:fixture-only@{HOST}/{DATABASE}"
        for uri in ("",base.replace(HOST,HOST.replace(".c-5","-pooler.c-5")),base.replace(HOST,"wrong.example"),
                    base.replace(DATABASE,"hdvia"),base.replace(USER,"hdvia_runtime"),
                    base.replace(":fixture-only",""),base+"?sslmode=disable",base+"?hostaddr=127.0.0.1",
                    base+"?channel_binding=disable",base+"?sslmode=require&sslmode=verify-full",
                    base+"?service=wrong",base+"?sslrootcert=bad",base+"#fragment"):
            with self.subTest(uri=uri.split("@")[-1]):
                with self.assertRaises(Hold):target_params(uri)

    def test_safe_error_categories(self):
        examples=[
            ("password authentication failed for user fixture", "AUTH_PASSWORD"),
            ("channel binding required, but server did not offer", "AUTH_CHANNEL_BINDING"),
            ("SSL error: certificate verify failed", "TLS_CA_OR_CERT"),
            ("connection refused", "TCP_REFUSED"),
            ("could not translate host name", "DNS"),
            ("connection timed out", "TCP_TIMEOUT"),
            ("unexpected error with postgresql://user:FAKE_FIXTURE_PASSWORD@host/db","UNCLASSIFIED"),
        ]
        for raw,expected in examples:
            with self.subTest(category=expected):
                got=operational_category(RuntimeError(raw))
                self.assertEqual(got,expected)
                self.assertNotIn("FAKE_FIXTURE_PASSWORD",got)
        class PasswordFailure(Exception):
            sqlstate="28P01"
        self.assertEqual(operational_category(PasswordFailure("opaque")), "AUTH_PASSWORD")

    def test_exact_migration_pin(self):
        raw=SQL_PATH.read_bytes()
        body=verified_body(raw)
        self.assertIn("CREATE ROLE hdvia_preview_map_quota_owner",body)
        self.assertNotIn("\nCOMMIT;",body)
        with self.assertRaises(Hold):verified_body(raw+b"\n-- changed")


def integration():
    assert os.environ.get("GITHUB_ACTIONS")=="true"
    assert os.environ.get("GITHUB_REF")=="refs/heads/qa/hdvia-d31d3196-private-vector-delivery"
    port=int(os.environ["QA_PG_PORT"])
    def local(user):
        return psycopg.connect(host="127.0.0.1",port=port,user=user,dbname=DATABASE,
            password="local_ci_fixture_only",connect_timeout=5)
    with local("postgres") as admin:
        admin.execute("CREATE ROLE hdvia_migrator LOGIN CREATEROLE PASSWORD 'local_ci_fixture_only'")
        admin.execute("CREATE ROLE hdvia_runtime LOGIN NOINHERIT PASSWORD 'local_ci_fixture_only'")
        admin.execute("ALTER DATABASE hdvia_preview OWNER TO hdvia_migrator")
        admin.execute("CREATE TABLE public.unrelated_fixture(n int)")
        admin.execute("GRANT SELECT ON public.unrelated_fixture TO hdvia_runtime")
    with local(USER) as db:
        before=preflight(db)
        db.execute(verified_body(SQL_PATH.read_bytes()),prepare=False)
        results=verify_objects(db,before)
        assert results=={"acl_checks":11,"empty_budget":True,"reserve_denied":True,"existing_acl_unchanged":True}
        # Exercise atomic rollback of all quota DDL, leaving prior objects intact.
        db.rollback()
    with local(USER) as db:
        assert preflight(db)["existing_acl"]==before["existing_acl"]
        db.execute(verified_body(SQL_PATH.read_bytes()),prepare=False)
        results=verify_objects(db,before)
    with local("hdvia_runtime") as db:
        assert db.execute("SELECT map_quota.reserve_tile(1)").fetchone()==(False,)
    print("DIRECT_EXECUTOR_QA",json.dumps({"test":"LOCALHOST_FIXTURE_ONLY","preconditions":True,"atomic_rollback":True,
         "commit":True,"runtime_denies":True,**results},sort_keys=True))


if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(GuardTests)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():raise SystemExit(1)
    integration()
