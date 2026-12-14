"""Fixed, numeric stage metrics only; isolated telemetry parser contract."""
import unittest
from flask import Response
from qa.performance_probe import record_server_timing

class PerformancePhaseMetrics(unittest.TestCase):
    def test_all_supported_stage_metrics(self):
        response=Response("")
        response.headers.add("Server-Timing","app;dur=10, db_connect;dur=1, db_sql;dur=2, ai;dur=6, context;dur=1, analysis;dur=4, reference;dur=0, postprocess;dur=2")
        metrics={}
        record_server_timing(response,metrics)
        self.assertEqual(set(metrics),{"app","db_connect","db_sql","ai","context","analysis","reference","postprocess"})
        self.assertEqual(metrics["analysis"],[0.004])
        self.assertEqual(metrics["reference"],[0.0])
    def test_ignore_unknown_or_invalid_values(self):
        response=Response("")
        response.headers.add("Server-Timing","analysis;dur=NaN, context;dur=-5, reference;dur=inf, postprocess;dur=bad, username;dur=1, app;dur=3")
        metrics={}
        record_server_timing(response,metrics)
        self.assertEqual(metrics,{"app":[0.003]})
    def test_multiple_measurements_are_retained(self):
        metrics={}
        for ms in (1,3,5):
            response=Response("")
            response.headers.add("Server-Timing",f"analysis;dur={ms}")
            record_server_timing(response,metrics)
        self.assertEqual(metrics["analysis"],[.001,.003,.005])
if __name__=="__main__":
    unittest.main()
