"""Read-only 11-capability session, bundle checks and legacy path invariants."""
import importlib.util
import json
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import hdvia_neural as nn
from hdvia_neural import four_capabilities as f, metacognition as m, metacognition_cpu as mc
from hdvia_neural.example import examples
from iai_core import inventory


def bundle(path,schema,files):
    manifest={"schema":schema,"candidate_commit":"a"*40,"synthetic_only":True,
              "release_authorized":False,"files":{k:sha256(v).hexdigest() for k,v in files.items()}}
    with ZipFile(path,"x") as z:
        for k,v in files.items():z.writestr(k,v)
        z.writestr("manifest.json",json.dumps(manifest))
    return sha256(path.read_bytes()).hexdigest()


class Connection(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("hdvia_neural.iai_connection"),
                             "missing unified offline IAI connection")
        from hdvia_neural import iai_connection as c
        self.c=c

    def test_all_groups_and_mismatch_rejected(self):
        c=self.c
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            rows=list(examples())
            nn.train([r for r in rows if r["split"]=="train"],
                     [r for r in rows if r["split"]=="validation"],root,epochs=5)
            base=nn.load_checkpoint(root/"best.npz")
            old=m.fit(base,m.synthetic_cases("train"),m.synthetic_cases("cal"),epochs=2)
            members=mc.upgrade(base,old,mc.challenge_cases("train",16),mc.challenge_cases("cal",16),epochs=2)
            m.save_candidate(old,root/"prior.training.json")
            for i,member in enumerate(members,1):m.save_candidate(member,root/f"member-{i}.training.json")
            four=f.fit(base,f.demo_cases("train",16,base=base),f.demo_cases("cal",16,base=base),epochs=2)
            f.save(four,root/"selected.training.json")
            mf={"base-best.npz":(root/"best.npz").read_bytes(),"prior.training.json":(root/"prior.training.json").read_bytes(),
                "report.json":b"{}"}
            mf.update({f"member-{i}.training.json":(root/f"member-{i}.training.json").read_bytes() for i in (1,2,3)})
            ff={"base-best.npz":mf["base-best.npz"],"verified-report.training.json":b"{}",
                **{name:(root/"selected.training.json").read_bytes() for name in
                   ("prior-R8.training.json","selected.training.json","round-1.training.json","round-2.training.json","round-3.training.json")}}
            p=root/"meta.zip";q=root/"four.zip"
            ph=bundle(p,c.META_SCHEMA,mf);qh=bundle(q,c.FOUR_SCHEMA,ff)
            session=c.open_session(p,q,meta_sha256=ph,four_sha256=qh)
            before=inventory()
            report=c.smoke(session)
            from neural_runtime_pack import export, load
            import numpy as np
            data=export(p,q,ph,qh)
            pin=sha256(data).hexdigest()
            packed=load(data,pin)
            self.assertEqual(c.smoke(packed),report)
            for original,restored in zip(session._members,packed._members):
                self.assertTrue(all(np.array_equal(a,b) for a,b in zip(original.weights,restored.weights)))
            self.assertTrue(all(np.array_equal(a,packed._specialists.weights[k]) for k,a in session._specialists.weights.items()))
            with self.assertRaises(ValueError):load(data+b"x",pin)
            self.assertEqual(report["groups_connected"],11)
            self.assertEqual(report["groups_exercised"],11)
            self.assertTrue(report["legacy_unchanged"])
            self.assertFalse(report["release_authorized"])
            self.assertEqual(inventory(),before)
            self.assertEqual(len(before),28)
            with self.assertRaises(ValueError):c.open_session(p,q,meta_sha256="0"*64,four_sha256=qh)
            bad=root/"bad.zip"
            bh=bundle(bad,c.FOUR_SCHEMA,{**ff,"base-best.npz":b"different"})
            with self.assertRaises(ValueError):c.open_session(p,bad,meta_sha256=ph,four_sha256=bh)
            with self.assertRaises(ValueError):session.review("unregistered")
            with self.assertRaises(ValueError):session.review("audio",samples=[0]*4000,sample_rate=16000,consent=False)
            self.assertEqual(sha256(p.read_bytes()).hexdigest(),ph)
            self.assertEqual(sha256(q.read_bytes()).hexdigest(),qh)


if __name__=="__main__":
    unittest.main()
