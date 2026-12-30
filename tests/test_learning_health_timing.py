"""Check that diagnostics keep readiness gates and expose durations only."""
import unittest
from unittest.mock import MagicMock, patch

from qa.performance_probe import record_server_timing


class TimingParserTests(unittest.TestCase):
    def test_measurement_labels_are_explicit_and_complete(self):
        names = ("bootstrap", "db_open", "db_verify", "learning_probe", "resolve",
                 "recognition", "ledger", "typed_read", "retrieval", "evidence_filter",
                 "synthesis")
        response = MagicMock()
        response.headers.getlist.return_value = [
            ", ".join(name + ";dur=3" for name in names),
            "user;dur=2, ledger;dur=NaN, db_verify;dur=-3, db_open;dur=inf",
        ]
        measurements = {}
        record_server_timing(response, measurements)
        self.assertEqual(measurements, {name: [.003] for name in names})


class HealthTimingTests(unittest.TestCase):
    def test_learning_health_keeps_readiness_check_and_stop(self):
        import app as service
        connection = MagicMock(backend="postgres")
        disabled = {"enabled": False, "language_ready": False,
                    "model_ready": False, "national_ready": False, "probe": False}
        with (
            patch.object(service, "database_url", return_value="configured"),
            patch.object(service, "persistent_db_connect", return_value=connection),
            patch.object(service, "verify_runtime") as verify,
            patch("guide_cycle.health", return_value=disabled),
        ):
            response = service.app.test_client().get("/health?learning=1&probe=private-value")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), disabled)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertNotIn("private-value", response.headers["Server-Timing"])
        verify.assert_called_once_with(connection)
        connection.close.assert_called_once()
        measurements = {}
        record_server_timing(response, measurements)
        for name in ("app", "bootstrap", "db_connect", "db_open", "db_verify", "learning_probe"):
            self.assertEqual(len(measurements.get(name, [])), 1, name)

    def test_failure_still_returns_503_before_probe(self):
        import app as service
        with (
            patch.object(service, "database_url", return_value="configured"),
            patch.object(service, "db", side_effect=service.RuntimeDatabaseHold("HDVIA_DB_UNAVAILABLE")),
            patch("guide_cycle.health") as probe,
        ):
            response = service.app.test_client().get("/health?learning=1")
        self.assertEqual(response.status_code, 503)
        probe.assert_not_called()
        self.assertNotIn("learning_probe", response.headers["Server-Timing"])
