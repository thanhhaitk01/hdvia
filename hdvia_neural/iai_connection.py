"""One explicitly opened, read-only CPU session for all eleven HDVIA heads.

This module is deliberately excluded from the Vercel bundle. It verifies two
private synthetic checkpoint archives, each pinned by its external SHA-256,
and calls only existing local advisory entry points. No automatic activation,
configuration write, source call, scheduler, learning, or publication.
"""
import argparse
import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile

from . import HEADS, predict, load_checkpoint
from ._checkpoint import checksum
from . import metacognition as meta, metacognition_cpu as cpu, four_capabilities as four

META_SCHEMA = "HDVIA-PRIVATE-CPU-CHECKPOINT-V2"
FOUR_SCHEMA = "HDVIA-FOUR-CPU-R9"
META_FILES = frozenset(("base-best.npz", "prior.training.json", "member-1.training.json",
                        "member-2.training.json", "member-3.training.json", "report.json"))
FOUR_FILES = frozenset(("base-best.npz", "prior-R8.training.json", "selected.training.json",
                        "verified-report.training.json", "round-1.training.json",
                        "round-2.training.json", "round-3.training.json"))
MAX_ARCHIVE = 32*1024*1024
MAX_MEMBER = 8*1024*1024
# Map the established groups to existing layers/process IDs; no canonical
# registry additions, renumbering, ownership changes or new triggers.
_BINDINGS = {
    "semantics": (1,"core",("04","07","10")),
    "context": (2,"perception",("04","07","10")),
    "relations": (3,"memory",("03","04","07","10")),
    "routing": (4,"adaptive_routing",("08","09","10")),
    "language": (5,"specialists",("07","10")),
    "vision": (6,"perception",("05","10")),
    "metacognition": (7,"evaluation",("03","10","19","22","25","26")),
    "audio": (8,"perception",("10","19","22")),
    "forecast": (9,"specialists",("08","09","10","22")),
    "source": (10,"adaptive_routing",("01","02","03","04","06","07")),
    "interface": (11,"evaluation",("18","19","20","25","26")),
}


def connection_map():
    """Validate against, rather than replace, the authoritative IAI registry."""
    from iai_core import LAYERS, inventory
    current=inventory()
    if len(current)!=28 or set(current)!={f"{i:02}" for i in range(1,29)}:
        raise ValueError("Existing process registry not recognized")
    if set(_BINDINGS)!=set(HEADS)|set(four.HEADS)|{"metacognition"}:
        raise ValueError("Neural group inventory mismatch")
    if any(layer not in LAYERS or not set(ids)<=set(current)
           for _,layer,ids in _BINDINGS.values()):
        raise ValueError("Connection refers to unavailable existing process")
    return {name:{"group":idx,"layer":layer,"review_processes":list(ids),
                  "mode":"OFFLINE_SHADOW_ONLY","dispatch_authorized":False}
            for name,(idx,layer,ids) in _BINDINGS.items()}


def _read_bundle(path,expected,schema,files,needed):
    """Bounded, exact-name, external-hash-pinned archive read; never extractall."""
    if not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected):
        raise ValueError("Explicit expected archive SHA-256 required")
    try:
        with Path(path).open("rb") as stream:
            digest=sha256();size=0
            while block:=stream.read(1024*1024):
                size+=len(block)
                if size>MAX_ARCHIVE:raise ValueError("Oversized private checkpoint archive")
                digest.update(block)
            if digest.hexdigest()!=expected:raise ValueError("Archive SHA-256 mismatch")
            stream.seek(0)
            with ZipFile(stream) as z:
                info=z.infolist()
                names=[i.filename for i in info]
                if (len(names)!=len(set(names)) or set(names)!=files|{"manifest.json"}
                        or any(i.file_size>MAX_MEMBER or i.is_dir() or i.flag_bits&1 for i in info)
                        or sum(i.file_size for i in info)>MAX_ARCHIVE):
                    raise ValueError("Unexpected or oversized bundle members")
                if z.getinfo("manifest.json").file_size>16384:
                    raise ValueError("Oversized manifest")
                m=json.loads(z.read("manifest.json"))
                if (not isinstance(m,dict) or m.get("schema")!=schema
                        or m.get("synthetic_only") is not True or m.get("release_authorized") is not False
                        or not isinstance(m.get("candidate_commit"),str)
                        or not re.fullmatch(r"[0-9a-f]{40}",m["candidate_commit"])
                        or not isinstance(m.get("files"),dict) or set(m["files"])!=files):
                    raise ValueError("Unrecognized non-release bundle")
                out={}
                for name in files:
                    raw=z.read(name)
                    if sha256(raw).hexdigest()!=m["files"][name]:
                        raise ValueError("Bundle member SHA-256 mismatch")
                    if name in needed:out[name]=raw
                return out,m["candidate_commit"]
    except (BadZipFile, RuntimeError, KeyError, TypeError) as exc:
        raise ValueError("Invalid private checkpoint bundle") from exc


def _freeze(base,members,specialists):
    for a in base.arrays.values():a.setflags(write=False)
    for c in members:
        for a in c.weights:a.setflags(write=False)
    for a in specialists.weights.values():a.setflags(write=False)


@dataclass(frozen=True)
class Session:
    _base: object
    _members: tuple
    _specialists: object
    _commits: tuple

    def bindings(self):
        return connection_map()

    def review(self,group,**inputs):
        """Accept explicit local inputs; return separate advice, never dispatch."""
        from iai_core import offline_specialist_review
        from self_evaluation_engine import SelfEvaluationEngine
        if group not in _BINDINGS:raise ValueError("Unregistered neural group")
        layout=self.bindings()[group]
        if group in HEADS:
            if set(inputs)!={"pixels" if group=="vision" else "text"}:
                raise ValueError("Unexpected base-head inputs")
            out=predict(self._base,group,**inputs)
        elif group=="metacognition":
            if set(inputs)!={"result","question","review"}:
                raise ValueError("Explicit QA receipt and permissions required")
            out=SelfEvaluationEngine().evaluate_metacognition(
                inputs["result"],question=inputs["question"],base=self._base,
                candidates=self._members,review=inputs["review"])
        else:
            out=offline_specialist_review(group,self._base,self._specialists,**inputs)
            if (out.get("mode")!="OFFLINE_SHADOW_ONLY" or
                    out.get("review_processes")!=layout["review_processes"]):
                raise ValueError("Specialist route differs from connection map")
            out=out["result"]
        return {**layout,"name":group,"result":out,"release_authorized":False,
                "publication_authorized":False,"deployment_authorized":False,
                "dispatch_authorized":False,"acceptance_credit":False}


def open_session(meta_path,four_path,*,meta_sha256,four_sha256):
    """Verify full archives and common frozen base; load only required weights."""
    connection_map()
    names=("member-1.training.json","member-2.training.json","member-3.training.json")
    m,mcmt=_read_bundle(meta_path,meta_sha256,META_SCHEMA,META_FILES,{"base-best.npz",*names})
    f,fcmt=_read_bundle(four_path,four_sha256,FOUR_SCHEMA,FOUR_FILES,{"base-best.npz","selected.training.json"})
    if m["base-best.npz"]!=f["base-best.npz"]:
        raise ValueError("Two private checkpoints do not share the exact base")
    # Fixed trusted names only; TemporaryDirectory is private and removed
    # before returning the in-memory, non-training session.
    with TemporaryDirectory(prefix="hdvia-neural-connection-") as tmp:
        p=Path(tmp)
        for name,raw in {**m,"selected.training.json":f["selected.training.json"]}.items():
            (p/name).write_bytes(raw)
        base=load_checkpoint(p/"base-best.npz")
        members=tuple(meta.load_candidate(p/name,base) for name in names)
        specialist=four.load(p/"selected.training.json",base)
        cpu._validate_members(base,members)
        four._compatible(base,specialist)
    _freeze(base,members,specialist)
    return Session(base,members,specialist,(mcmt,fcmt))


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def smoke(session):
    """Exercise exactly 11 explicit calls; only synthetic/local contract fixtures."""
    import numpy as np
    from iai_core import inventory,request_review,LAYERS,REGIONS
    from self_evaluation_engine import SelfEvaluationEngine
    from .example import examples
    base=session._base
    frozen=checksum(base.arrays,base.meta)
    policy={"reasoning_strategy":"OPERATIONAL_REVIEW","stable_fast_path":False}
    old_layout=inventory()
    old_request=request_review("Sample route","ROUTE",["ROUTE"],policy)
    fixture={"data_status":"PARTIAL","cognition":{},"knowledge_gaps":["fixture"]}
    baseline=SelfEvaluationEngine().evaluate(fixture)
    tested=[]
    for h in HEADS:
        row=next(x for x in examples() if x["head"]==h and x["split"]=="test")
        inputs={"pixels":row["pixels"]} if h=="vision" else {"text":row["text"]}
        direct=predict(base,h,**inputs)
        out=session.review(h,**inputs)
        _require(direct==out["result"] and not out["dispatch_authorized"], f"{h}: legacy result changed")
        tested.append({"group":out["group"],"name":h,"connected":True,"result_matches_legacy":True})
    checks={
        "metacognition":{"result":fixture,"question":"Sample missing evidence","review":{}},
        "audio":{"samples":np.zeros(4000),"sample_rate":16000,"consent":True},
        "forecast":{"history":[.40,.43,.45,.47,.49,.48,.47,.49,.52,.54,.53,.56]},
        "source":{"question":"fictional tourism evidence","sources":[
            four.Source("fictional tourism official information","family-a",True,True,True,.9,.9),
            four.Source("fictional blocked material","family-b",True,False,True,.99,.99),
            four.Source("fictional duplicate","family-a",True,True,True,.7,.8)]},
        "interface":{"context":"responsive viewport","measurements":[390,500,1,3,3100,0]},
    }
    for h,inputs in checks.items():
        out=session.review(h,**inputs);value=out["result"]
        if h=="metacognition":
            _require(value["existing_evaluation"]==baseline and value["decision"]["action"]=="HOLD_RIGHTS", "Metacognition guard failed")
        elif h=="audio":_require(value["diagnosis"]=="SILENCE" and not value["audio_retained"], "Audio guard failed")
        elif h=="forecast":_require(0<=value["lower"]<=value["point"]<=value["upper"]<=1 and not value["operational_authorized"], "Forecast guard failed")
        elif h=="source":_require(len(value["ranked"])==1 and value["ranked"][0]["index"]!=1 and not value["fetch_authorized"], "Source guard failed")
        elif h=="interface":_require(set(value["measured_defects"])=={"OVERFLOW","ACCESSIBILITY","CONTRAST","LATENCY"} and not value["modify_authorized"], "Interface guard failed")
        _require(not any(out[k] for k in ("dispatch_authorized","publication_authorized","deployment_authorized","acceptance_credit")), f"{h}: unexpected authorization")
        tested.append({"group":out["group"],"name":h,"connected":True,"guard_passed":True})
    unchanged=(old_layout==inventory() and old_request==request_review("Sample route","ROUTE",["ROUTE"],policy)
               and baseline==SelfEvaluationEngine().evaluate(fixture)
               and frozen==checksum(base.arrays,base.meta))
    if not unchanged:raise ValueError("Existing IAI evaluation/request path changed")
    return {"mode":"OFFLINE_SHADOW_ONLY","groups_connected":len(session.bindings()),
            "groups_exercised":len(tested),"bindings":session.bindings(),"checks":tested,
            "existing_processes":len(old_layout),"layers":len(LAYERS),"regions":len(REGIONS),
            "legacy_unchanged":unchanged,"base_weights_unchanged":True,
            "checkpoint_commits":list(session._commits),"provider_calls":0,"warehouse_writes":0,
            "release_authorized":False,"acceptance_credit":False,"synthetic_only":True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--meta",type=Path,required=True);p.add_argument("--specialists",type=Path,required=True)
    p.add_argument("--meta-sha256",required=True);p.add_argument("--four-sha256",required=True)
    args=p.parse_args()
    session=open_session(args.meta,args.specialists,meta_sha256=args.meta_sha256,four_sha256=args.four_sha256)
    print(json.dumps(smoke(session),indent=2,allow_nan=False))


if __name__=="__main__":
    main()
