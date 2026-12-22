"""Verify the Actions storage boundary without live credentials or network."""
import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

import learning_candidate_ledger as ledger


class WriterTLS(unittest.TestCase):
    def test_claim_requires_trusted_roots_and_redacts_failure(self):
        class DriverError(Exception):
            sqlstate = "42501"

        connect = Mock(side_effect=DriverError("private driver detail"))
        driver = SimpleNamespace(connect=connect, Error=DriverError)
        out = io.StringIO()
        with (patch.dict(sys.modules, {"psycopg": driver}),
              patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}),
              patch.object(sys, "argv", ["ledger", "claim", "a" * 40]),
              patch.object(ledger, "workflow_run", return_value=123),
              patch.object(ledger, "writer_dsn", return_value="private url"),
              redirect_stdout(out)):
            self.assertEqual(ledger.main(), 1)
        self.assertEqual(connect.call_args.kwargs["sslrootcert"],
                         "/etc/ssl/certs/ca-certificates.crt")
        self.assertIn("42501", out.getvalue())
        self.assertIn("HOLD_CANDIDATE_STORAGE", out.getvalue())
        self.assertNotIn("private", out.getvalue())
