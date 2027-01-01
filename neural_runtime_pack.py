"""Private, bounded inference-only export. Never use this pack for training.
Training history remains in original, hash-pinned private archives.
"""
import hashlib, io, json, re
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import numpy as np
from hdvia_neural import iai_connection as c, metacognition as m, metacognition_cpu as mc, four_capabilities as f
from hdvia_neural._checkpoint import _array, checksum, load_checkpoint
from hdvia_neural._data import HIDDEN
MAX_BYTES=1024*1024
SCHEMA="HDVIA-PRIVATE-INFERENCE-V1"
META_SHAPES=((HIDDEN+m.N_SIGNALS,m.UNITS),(m.UNITS,),(m.UNITS,len(m.ACTIONS)),(len(m.ACTIONS),))
def _hash(b):return hashlib.sha256(b).hexdigest()
def _check_pin(s):
    if not isinstance(s,str) or not re.fullmatch("[0-9a-f]{64}",s):raise ValueError("Expected SHA256 pin")
def _npy(a):
    b=io.BytesIO();np.save(b,a,allow_pickle=False);return b.getvalue()
def export(r8,r9,sha8,sha9):
    session=c.open_session(r8,r9,meta_sha256=sha8,four_sha256=sha9)
    # Same checked base and exact float32 weights, no training history
    # duplicated for metacognition/specialists. Original archives retained.
    with ZipFile(r8) as z: base=z.read("base-best.npz")
    meta={"schema":SCHEMA,"synthetic_only":True,"release_authorized":False,"training_authorized":False,
          "archive_pins":[sha8,sha9],"commits":list(session._commits),"base_hash":_hash(base),
          "meta_calibration":[{"temperature":x.temperature,"ready_threshold":x.ready_threshold} for x in session._members],
          "four_calibration":{"radius":session._specialists.radius,"mode":session._specialists.forecast_mode}}
    out=io.BytesIO()
    with ZipFile(out,"w",compression=ZIP_DEFLATED,compresslevel=6) as z:
        z.writestr("base.npz",base)
        z.writestr("manifest.json",json.dumps(meta,separators=(",",":")))
        for i,member in enumerate(session._members):
            for j,a in enumerate(member.weights):z.writestr(f"m{i}-{j}.npy",_npy(a))
        for name,a in session._specialists.weights.items():z.writestr(f"f-{name}.npy",_npy(a))
    payload=out.getvalue()
    if len(payload)>MAX_BYTES:raise ValueError("Pack exceeds runtime cap")
    return payload
def load(payload, expected):
    _check_pin(expected)
    if not isinstance(payload,bytes) or not 0<len(payload)<=MAX_BYTES or _hash(payload)!=expected:
        raise ValueError("Wrong private inference pack hash or size")
    expected_names={"base.npz","manifest.json",*[f"m{i}-{j}.npy" for i in range(3) for j in range(4)],*[f"f-{k}.npy" for k in f._shapes()]}
    with ZipFile(io.BytesIO(payload)) as z:
        infos=z.infolist()
        if len(infos)!=len(expected_names) or set(x.filename for x in infos)!=expected_names or sum(x.file_size for x in infos)>MAX_BYTES:
            raise ValueError("Unexpected private pack layout")
        meta=json.loads(z.read("manifest.json"))
        if (meta.get("schema")!=SCHEMA or meta.get("synthetic_only") is not True
            or meta.get("release_authorized") is not False or meta.get("training_authorized") is not False
            or len(meta.get("archive_pins",[]))!=2 or len(meta.get("commits",[]))!=2
            or len(meta.get("meta_calibration",[]))!=3):raise ValueError("Invalid inference manifest")
        for pin in meta["archive_pins"]:_check_pin(pin)
        if not all(isinstance(x,str) and re.fullmatch("[0-9a-f]{40}",x) for x in meta["commits"]):raise ValueError("Invalid commits")
        raw=z.read("base.npz")
        if _hash(raw)!=meta["base_hash"]:raise ValueError("Base hash mismatch")
        with TemporaryDirectory(prefix="hdvia-neural-inference-") as tmp:
            p=Path(tmp)/"base.npz";p.write_bytes(raw);base=load_checkpoint(p)
        digest=checksum(base.arrays,base.meta);members=[]
        for i,cal in enumerate(meta["meta_calibration"]):
            t,threshold=cal["temperature"],cal["ready_threshold"]
            if t not in (.5,.75,1.,1.5,2.,3.,5.) or (threshold is not None and threshold not in (.5,.6,.7,.8,.9,.95,.99)):raise ValueError("Invalid calibration")
            weights=tuple(_array(z,f"m{i}-{j}",shape) for j,shape in enumerate(META_SHAPES))
            if not all(np.isfinite(a).all() for a in weights):raise ValueError("Invalid weights")
            members.append(m.Candidate(digest,weights,t,threshold,frozenset()))
        w={k:_array(z,f"f-{k}",shape) for k,shape in f._shapes().items()}
        cal=meta["four_calibration"];radius,mode=cal["radius"],cal["mode"]
        if not all(np.isfinite(a).all() for a in w.values()) or type(radius) not in (float,int) or not 0<=radius<=1 or mode not in ("NEURAL_RESIDUAL","LINEAR","PERSISTENCE"):
            raise ValueError("Invalid specialist calibration or weights")
        specialist=f.Candidate(digest,w,frozenset(),radius,mode)
    mc._validate_members(base,members);f._compatible(base,specialist);c._freeze(base,members,specialist)
    return c.Session(base,tuple(members),specialist,tuple(meta["commits"]))

def read_neon(expected):
    """Use the same configured DB with strict read-only and a hash-pinned row."""
    _check_pin(expected)
    from persistent_db import database_url
    import psycopg
    url=database_url()
    if not url:raise ValueError("No configured private database")
    with psycopg.connect(url,connect_timeout=3) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '2500ms'")
        conn.execute("SET LOCAL lock_timeout = '500ms'")
        row=conn.execute("SELECT payload FROM hdvia_neural_private.inference_packs WHERE sha256 = %s AND octet_length(payload) <= %s",(expected,MAX_BYTES)).fetchone()
        if not row:raise ValueError("Pinned private inference pack missing")
        payload=bytes(row[0])
    return load(payload,expected)
