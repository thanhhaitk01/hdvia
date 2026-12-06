import unittest
from scripts.beta3_factual_probes import marker_check,run,CASES

class FactualProbeTests(unittest.TestCase):
    def test_marker_boundaries(self):
        self.assertEqual(marker_check("Thời kỳ thế kỷ XV đến XIX",[["xv","15"],["xix","19"]]),[])
        self.assertEqual(marker_check("Năm 18020",[["1802"]]),[["1802"]])

    def test_results_never_certify_independent_accuracy(self):
        class Engine:
            def answer(self,q):
                return {"ok":True,"answer":"QA","data_status":"VERIFIED"}
        report=run(Engine())
        self.assertEqual(report["total"],len(CASES))
        self.assertEqual(report["counts"],{"MARKERS_MISSING":len(CASES)})
        self.assertIsNone(report["official_accuracy"])
        self.assertEqual(report["independent_human_reviewed"],0)
