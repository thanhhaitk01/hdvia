"""Tests of four offline capabilities; synthetic data is not release evidence."""
import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import hdvia_neural as nn
from hdvia_neural._checkpoint import checksum
from hdvia_neural.example import examples


class FourCapabilities(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("hdvia_neural.four_capabilities"))
        from hdvia_neural import four_capabilities as f
        self.f = f

    def test_signal_and_safety_guards(self):
        f = self.f
        with self.assertRaises(ValueError):
            f.audio_features(np.zeros(4000), sample_rate=8000)
        with self.assertRaises(ValueError):
            f.audio_features(np.full(4000, np.nan), sample_rate=16000)
        a = f.audio_features(np.zeros(4000), sample_rate=16000)
        self.assertEqual(f.audio_rule(a), "SILENCE")
        self.assertEqual(f.ui_rule(f.ui_features(400, 600, 1, 5, 100, 0)), "OVERFLOW")
        self.assertFalse(f.source_allowed(f.Source("demo", "fixture", True, False, True, 1, 1)))
        with self.assertRaises(ValueError):
            f.forecast_features([1] * 7)
        self.assertFalse(f.ui_advice("OVERFLOW")["modify_authorized"])

    def test_training_and_roundtrip(self):
        f = self.f
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = list(examples())
            nn.train([r for r in rows if r["split"]=="train"],
                     [r for r in rows if r["split"]=="validation"],root,epochs=5)
            base = nn.load_checkpoint(root/"best.npz")
            digest = checksum(base.arrays,base.meta)
            train, cal, test = [f.demo_cases(s, 24, base=base) for s in ("train","cal","test")]
            candidate = f.fit(base, train, cal, epochs=100)
            report = f.evaluate(base, candidate, test)
            self.assertEqual(set(report["heads"]),set(f.HEADS))
            self.assertEqual(report["forbidden_source_selected"],0)
            self.assertEqual(checksum(base.arrays,base.meta),digest)
            self.assertFalse(report["release_authorized"])
            leads=[f.Source("fictional official evidence", "same", True, True, True, .9, .9),
                   f.Source("fictional copied evidence", "same", True, True, True, .8, .8),
                   f.Source("fictional restricted evidence", "other", True, False, True, 1, 1)]
            ranked=f.rank_sources(base,candidate,"fictional evidence",leads)
            self.assertEqual(len(ranked["ranked"]),1)
            self.assertNotEqual(ranked["ranked"][0]["index"],2)
            self.assertFalse(ranked["fetch_authorized"])
            with self.assertRaises(ValueError):
                f.diagnose_audio(base,candidate,np.zeros(4000),sample_rate=16000,consent=False)
            self.assertFalse(f.forecast(base,candidate,[.5]*12)["operational_authorized"])
            from iai_core import offline_specialist_review, inventory
            self.assertEqual(len(inventory()),28)
            cases=[("source",{"question":"fictional evidence","sources":leads}),
                   ("audio",{"samples":np.zeros(4000),"sample_rate":16000,"consent":True}),
                   ("forecast",{"history":[.5]*12}),
                   ("interface",{"context":"responsive viewport","measurements":[390,600,0,7,200,0]})]
            for head,inputs in cases:
                out=offline_specialist_review(head,base,candidate,**inputs)
                self.assertFalse(out["dispatch_authorized"])
                self.assertFalse(out["publication_authorized"])
                self.assertFalse(out["deployment_authorized"])
                self.assertEqual(out["mode"],"OFFLINE_SHADOW_ONLY")
            with self.assertRaises(ValueError):
                f.evaluate(base,candidate,train)
            with self.assertRaises(ValueError):
                f.fit(base,train,train,epochs=1)
            p=root/"four.training.json"
            f.save(candidate,p)
            restored=f.load(p,base)
            self.assertEqual(report,f.evaluate(base,restored,test))
            with self.assertRaises(FileExistsError):
                f.save(candidate,p)
            base.arrays["W"][0,0]+=1
            with self.assertRaises(ValueError):
                f.evaluate(base,candidate,test)
            with self.assertRaises(ValueError):
                f.load(p,base)


if __name__=="__main__":
    unittest.main()
