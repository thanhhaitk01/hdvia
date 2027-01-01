"""Independent CPU continuation and measured UI guard checks."""
import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import hdvia_neural as nn
from hdvia_neural._checkpoint import checksum
from hdvia_neural.example import examples
from hdvia_neural import four_capabilities as f


class RefineTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("hdvia_neural.four_refinement"))
        from hdvia_neural import four_refinement as r
        self.r=r

    def test_multifault_UI_and_prior_unchanged(self):
        with TemporaryDirectory() as tmp:
            rows=list(examples())
            nn.train([x for x in rows if x["split"]=="train"],
                     [x for x in rows if x["split"]=="validation"],Path(tmp),epochs=5)
            base=nn.load_checkpoint(Path(tmp)/"best.npz")
            old=f.fit(base,f.demo_cases("train",16,base=base),
                      f.demo_cases("cal",16,base=base),epochs=3)
            frozen=checksum(base.arrays,base.meta)
            before={k:v.copy() for k,v in old.weights.items()}
            train,dev,cal,test=[self.r.stress_cases(s,16,base=base) for s in ("train","dev","cal","test")]
            updated,info=self.r.refine(base,old,train,dev,cal,epochs=10)
            self.assertTrue(old.seen <= updated.seen)
            self.assertEqual(frozen,checksum(base.arrays,base.meta))
            self.assertTrue(all(np.array_equal(v,old.weights[k]) for k,v in before.items()))
            report=self.r.compare(base,old,updated,test)
            self.assertEqual(report["candidate"]["forbidden_source_selected"],0)
            self.assertEqual(report["candidate"]["heads"]["interface"]["measured_correct"],
                             report["candidate"]["heads"]["interface"]["cases"])
            self.assertFalse(report["release_authorized"])
            with self.assertRaises(ValueError):self.r.compare(base,old,updated,dev)
            with self.assertRaises(ValueError):
                self.r.refine(base,old,f.demo_cases("train",16,base=base),dev,cal,epochs=1)
            out=f.diagnose_interface(base,updated,"responsive viewport",[390,500,2,2,3000,1])
            self.assertEqual(out["diagnosis"],"OVERFLOW")
            self.assertEqual(set(out["measured_defects"]),{"OVERFLOW","ACCESSIBILITY","CONTRAST","LATENCY"})
            self.assertFalse(out["modify_authorized"])
            clean=f.diagnose_interface(base,updated,"responsive viewport",[390,390,0,7,100,0])
            self.assertEqual(clean["diagnosis"],"OK")


if __name__=="__main__": unittest.main()
