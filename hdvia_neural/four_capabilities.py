"""Four offline specialist heads sharing one frozen six-head representation.

The learned trunk is shared across source ranking, acoustic quality, numerical
forecasting and UI QA. All outputs are advisory; no network, speech playback,
weather service, code edit, publication, job dispatch or deployment occurs.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import os
import numpy as np

from ._checkpoint import Model, checksum
from ._data import HEADS as BASE_HEADS, HIDDEN, encode, features, normalized

HEADS = ("source", "audio", "forecast", "interface")
CLASSES = {
    "source": ("OTHER", "RELEVANT"),
    "audio": ("SILENCE", "CLIPPED", "NOISE", "VOICED_LIKE"),
    "interface": ("OK", "OVERFLOW", "ACCESSIBILITY", "CONTRAST", "LATENCY"),
    "forecast": ("point",),
}
SIGNALS, UNITS, MAX_ROWS, MAX_BYTES = 16, 48, 20000, 8*1024*1024
VERSION = "hdvia-four-specialists-v2"


@dataclass(frozen=True)
class Source:
    title: str
    family: str
    access_ok: bool
    rights_ok: bool
    scope_ok: bool
    authority: float
    freshness: float


@dataclass(frozen=True)
class Case:
    id: str
    group: str
    head: str
    context: str
    vector: tuple
    target: str | float
    eligible: bool = True


@dataclass(frozen=True)
class Candidate:
    digest: str
    weights: dict
    seen: frozenset
    radius: float
    forecast_mode: str


def _digest(base):
    if (not isinstance(base, Model) or set(base.meta.get("labels", ())) != set(BASE_HEADS)
            or not all(np.isfinite(a).all() for a in base.arrays.values())):
        raise ValueError("A verified compatible six-head checkpoint is required")
    return checksum(base.arrays, base.meta)


def _vec(values):
    a = np.asarray(values, dtype=np.float32)
    if a.shape != (SIGNALS,) or not np.isfinite(a).all() or (np.abs(a) > 1.00001).any():
        raise ValueError("Expected a bounded finite feature vector")
    return a


def _pad(values):
    return tuple(float(x) for x in _vec([*values, *([0.]*(SIGNALS-len(values)))]))


def _source_validate(src):
    if not isinstance(src, Source) or not isinstance(src.family, str) or not 1 <= len(src.family.strip()) <= 160:
        raise ValueError("Invalid source family")
    normalized("semantics", src.title, None)
    if any(type(v) is not bool for v in (src.access_ok,src.rights_ok,src.scope_ok)):
        raise ValueError("Explicit source review flags required")
    if any(type(v) not in (int,float) or not 0 <= v <= 1 for v in (src.authority,src.freshness)):
        raise ValueError("Invalid reviewed metadata")


def source_allowed(src):
    _source_validate(src)
    return src.access_ok and src.rights_ok and src.scope_ok


def source_features(base, question, src):
    _source_validate(src)
    q = normalized("semantics", question, None)
    d = normalized("semantics", src.title, None)
    a,b = set(q.split()),set(d.split())
    vectors = np.tanh(features([q,d]) @ base.arrays["W"] + base.arrays["b"])
    similarity = float(np.dot(vectors[0],vectors[1]) /
                       max(np.linalg.norm(vectors[0])*np.linalg.norm(vectors[1]),1e-8))
    return _pad([len(a&b)/len(a|b),len(a&b)/len(a),np.clip(similarity,-1,1),
                 src.authority,src.freshness,float(src.access_ok),float(src.rights_ok),
                 float(src.scope_ok), min(len(b)/24,1)])


def source_rule(v):
    """Fixed hybrid heuristic, not a relevance or independent-source proof."""
    return .35*v[0]+.15*v[1]+.1*(v[2]+1)/2+.25*v[3]+.15*v[4]


def audio_features(samples, *, sample_rate):
    """Bounded 16 kHz mono diagnostic, not speech recognition or synthesis."""
    a = np.asarray(samples,dtype=np.float32)
    if (type(sample_rate) is not int or sample_rate != 16000 or a.ndim != 1
            or not 1600 <= len(a) <= 160000 or not np.isfinite(a).all()
            or (np.abs(a)>1).any()):
        raise ValueError("Expected bounded mono 16 kHz PCM")
    rms=float(np.sqrt(np.mean(a*a)))
    peak=float(np.max(np.abs(a)))
    clipped=float((np.abs(a)>=.995).mean())
    zcr=float(np.mean(np.signbit(a[1:]) != np.signbit(a[:-1])))
    p=np.abs(np.fft.rfft(a*np.hanning(len(a))))**2
    p=p+1e-15
    freqs=np.fft.rfftfreq(len(a),1/sample_rate)
    total=p.sum()
    flatness=float(np.exp(np.log(p).mean())/p.mean())
    energy=[float(p[(freqs>=lo)&(freqs<hi)].sum()/total)
            for lo,hi in ((0,250),(250,750),(750,2000),(2000,4000),(4000,8001))]
    frame_rms=[np.sqrt(np.mean(x*x)) for x in np.array_split(a,8)]
    return _pad([rms,peak,clipped,zcr,flatness,*energy,
                 float(p.max()/total),float(np.mean(frame_rms)),float(np.std(frame_rms))])


def audio_rule(v):
    if v[0] < .012: return "SILENCE"
    if v[2] >= .025: return "CLIPPED"
    if v[4] >= .15 or v[3] >= .27: return "NOISE"
    return "VOICED_LIKE"


def ui_features(viewport, content, unlabeled, contrast, latency_ms, focus_failures):
    values=(viewport,content,unlabeled,contrast,latency_ms,focus_failures)
    if (any(type(x) not in (int,float) or not np.isfinite(x) for x in values)
            or not 50<=viewport<=10000 or not 0<=content<=100000
            or not 0<=unlabeled<=1000 or not 0<=focus_failures<=1000
            or not 1<=contrast<=21 or not 0<=latency_ms<=100000):
        raise ValueError("Invalid bounded UI review measurements")
    return _pad([min(max((content-viewport)/viewport,0),1), min(unlabeled/10,1),
                 contrast/21,min(latency_ms/4000,1),min(focus_failures/10,1),
                 min(viewport/2000,1)])


def ui_defects(v):
    """All independently measured fixture defects, preserving priority."""
    v=_vec(v)
    return tuple(label for present,label in (
        (v[0] > .005,"OVERFLOW"),
        (v[1] > 0 or v[4] > 0,"ACCESSIBILITY"),
        (v[2] < 4.5/21-1e-7,"CONTRAST"),
        (v[3] > .625,"LATENCY"),
    ) if present)


def ui_rule(v):
    return next(iter(ui_defects(v)),"OK")


def ui_advice(label):
    if label not in CLASSES["interface"]: raise ValueError("Unknown UI diagnosis")
    return {"diagnosis":label,"review_only":True,"modify_authorized":False,"deploy_authorized":False}


def forecast_features(history):
    """Twelve equally spaced normalized observations; no real-world schedule inferred."""
    a=np.asarray(history,dtype=np.float32)
    if a.shape!=(12,) or not np.isfinite(a).all() or (a<0).any() or (a>1).any():
        raise ValueError("Twelve normalized finite historical values required")
    return _pad([*a,float(a.mean()),float(a.std()),float(a[-1]-a[-2]),float(a[-1]-a[0])])


def _hash(kind, value):
    return sha256(encode([kind,value])).hexdigest()


def _split(base,cases,forbidden=()):
    if not isinstance(cases,(list,tuple)) or not 1<=len(cases)<=MAX_ROWS:
        raise ValueError("Invalid split size")
    seen,ids,inputs=set(),set(),set()
    rows={h:[] for h in HEADS}
    forbidden=set(forbidden)
    for c in cases:
        if (not isinstance(c,Case) or c.head not in HEADS or type(c.eligible) is not bool
                or any(not isinstance(v,str) or not 1<=len(v.strip())<=160 for v in (c.id,c.group))):
            raise ValueError("Invalid case")
        q=normalized("semantics",c.context,None)
        v=_vec(c.vector)
        i,g,k=_hash("id",c.id),_hash("group",c.group),_hash("input",[c.head,q,v.tolist()])
        if i in ids or k in inputs or {i,g,k}&forbidden:
            raise ValueError("Duplicate or cross-split case/source family")
        if c.head=="forecast":
            if type(c.target) not in (int,float) or not 0<=c.target<=1:
                raise ValueError("Invalid normalized target")
        elif c.target not in CLASSES[c.head]:
            raise ValueError("Invalid class")
        if c.head=="source" and not c.eligible and c.target=="RELEVANT":
            raise ValueError("Blocked source cannot be a usable target")
        ids.add(i);inputs.add(k);seen.update((i,g,k))
        rows[c.head].append((c,q,v))
    out={}
    for h,r in rows.items():
        if not r: raise ValueError("Each split must cover every head")
        context=np.tanh(features([q for _,q,_ in r]) @ base.arrays["W"] + base.arrays["b"])
        x=np.concatenate((context,np.stack([v for _,_,v in r])),axis=1)
        y=np.asarray([c.target if h=="forecast" else CLASSES[h].index(c.target) for c,_,_ in r])
        out[h]=(x,y,[c for c,_,_ in r])
    return out,frozenset(seen)


def _shapes():
    return {"W":(HIDDEN+SIGNALS,UNITS),"b":(UNITS,),
            **{k:shape for h in HEADS for k,shape in
               (("W_"+h,(UNITS,len(CLASSES[h]))),("b_"+h,(len(CLASSES[h]),)))}}


def _initial(seed):
    rng=np.random.default_rng(seed)
    return {k:(rng.normal(0,.12,shape).astype(np.float32) if k.startswith("W")
               else np.zeros(shape,dtype=np.float32)) for k,shape in _shapes().items()}


def _linear(x):
    return np.clip(x[:, HIDDEN+11] + x[:, HIDDEN+14], 0., 1.)


def _forecast_point(c,x):
    if c.forecast_mode=="LINEAR": return _linear(x)
    if c.forecast_mode=="PERSISTENCE": return x[:, HIDDEN+11]
    return _forward(c.weights,"forecast",x)[1][:,0]


def _forward(weights,h,x):
    a=np.tanh(x@weights["W"]+weights["b"])
    logits=a@weights["W_"+h]+weights["b_"+h]
    if h=="forecast":
        return a,np.clip(_linear(x)[:,None]+.18*np.tanh(logits),0,1)
    p=np.exp(logits-logits.max(axis=1,keepdims=True))
    return a,p/p.sum(axis=1,keepdims=True)


def fit(base,training,calibration,*,epochs=100,seed=2027):
    digest=_digest(base)
    if type(epochs) is not int or not 1<=epochs<=300: raise ValueError("Invalid epoch budget")
    data,seen=_split(base,training)
    cal,cal_seen=_split(base,calibration,seen)
    for h in HEADS:
        if h!="forecast" and (set(data[h][1])!=set(range(len(CLASSES[h])))
                              or set(cal[h][1])!=set(range(len(CLASSES[h])))):
            raise ValueError("All classes required in training and calibration")
    weights=_initial(seed)
    # Residual head starts exactly at the linear baseline; learn correction.
    weights["W_forecast"].fill(0)
    weights["b_forecast"].fill(0)
    rng=np.random.default_rng(seed)
    for _ in range(epochs):
        for h in rng.permutation(HEADS):
            x,y,_=data[h]
            order=rng.permutation(len(y))
            for start in range(0,len(y),64):
                ids=order[start:start+64]; xx=x[ids]
                a,p=_forward(weights,h,xx)
                if h=="forecast":
                    raw=a@weights["W_"+h]+weights["b_"+h]
                    residual=np.tanh(raw)
                    point=_linear(xx)[:,None]+.18*residual
                    d=2*(p-y[ids,None])*.18*(1-residual*residual)*((point>0)&(point<1))
                else:
                    d=p.copy();d[np.arange(len(ids)),y[ids]]-=1
                d=d.astype(np.float32)/len(ids)
                back=(d@weights["W_"+h].T)*(1-a*a)
                weights["W_"+h]-=.10*(a.T@d)
                weights["b_"+h]-=.10*d.sum(axis=0)
                weights["W"]-=.09*(xx.T@back)
                weights["b"]-=.09*back.sum(axis=0)
    x,y,_=cal["forecast"]
    if len(y)<16: raise ValueError("Forecast calibration needs at least 16 cases")
    predictions={"NEURAL_RESIDUAL":_forward(weights,"forecast",x)[1][:,0],
                 "LINEAR":_linear(x),"PERSISTENCE":x[:,HIDDEN+11]}
    losses={key:float(np.mean(np.abs(p-y))) for key,p in predictions.items()}
    simple=min(("LINEAR","PERSISTENCE"),key=losses.get)
    # Select the neural approach only if it improves the calibration baseline
    # by at least two percent. Test is not accessed for model selection.
    mode="NEURAL_RESIDUAL" if losses["NEURAL_RESIDUAL"] < .98*losses[simple] else simple
    error=np.sort(np.abs(predictions[mode]-y))
    ix=min(len(error)-1,int(np.ceil((len(error)+1)*.9))-1)
    radius=float(error[ix])
    if _digest(base)!=digest or not all(np.isfinite(a).all() for a in weights.values()):
        raise ValueError("Base changed or invalid model")
    return Candidate(digest,weights,seen|cal_seen,radius,mode)


def _compatible(base,c):
    if not isinstance(c,Candidate) or _digest(base)!=c.digest: raise ValueError("Incompatible base")


def _predict(base,c,head,context,vector):
    _compatible(base,c)
    h=np.tanh(features([normalized("semantics",context,None)])@base.arrays["W"]+base.arrays["b"])
    return _forward(c.weights,head,np.concatenate((h,_vec(vector)[None,:]),axis=1))[1][0]


def rank_sources(base,c,question,sources):
    """Rank already supplied, explicitly permitted leads; deduplicate publishers.
    Never fetch or approve a source. A family label must be externally reviewed.
    """
    if not isinstance(sources,(list,tuple)) or not 1<=len(sources)<=256: raise ValueError("Invalid leads")
    ranked=[]
    for i,s in enumerate(sources):
        if source_allowed(s):
            v=source_features(base,question,s)
            p=float(_predict(base,c,"source",question,v)[1])
            ranked.append((i,s.family.casefold().strip(),p))
    unique={}
    for i,fam,p in sorted(ranked,key=lambda t:-t[2]): unique.setdefault(fam,{"index":i,"score":p})
    return {"ranked":list(unique.values()),"fetch_authorized":False,"publish_authorized":False}


def diagnose_audio(base,c,samples,*,sample_rate,consent):
    if consent is not True: raise ValueError("Explicit consent required for audio processing")
    v=audio_features(samples,sample_rate=sample_rate)
    p=_predict(base,c,"audio","audio diagnostic",v)
    # Silence and clipping cannot be overridden by neural prediction.
    hard=audio_rule(v)
    return {"diagnosis":hard if hard in ("SILENCE","CLIPPED") else CLASSES["audio"][int(p.argmax())],
            "transcribed":False,"audio_retained":False,"advisory_only":True}


def forecast(base,c,history):
    v=forecast_features(history)
    _compatible(base,c)
    h=np.tanh(features([normalized("semantics","normalized series",None)])@base.arrays["W"]+base.arrays["b"])
    point=float(_forecast_point(c,np.concatenate((h,_vec(v)[None,:]),axis=1))[0])
    return {"point":point,"lower":max(0,point-c.radius),"upper":min(1,point+c.radius),
            "mode":c.forecast_mode,"operational_authorized":False,"advisory_only":True}


def diagnose_interface(base,c,context,measurements):
    v=ui_features(*measurements)
    p=_predict(base,c,"interface",context,v)
    hard=ui_rule(v)
    raw=CLASSES["interface"][int(p.argmax())]
    return {**ui_advice(hard),"raw_diagnosis":raw,
            "measured_defects":list(ui_defects(v)),
            "neural_review_needed":raw!=hard}


def evaluate(base,c,cases):
    _compatible(base,c)
    data,_=_split(base,cases,c.seen)
    report={};forbidden=0
    for h,(x,y,rows) in data.items():
        p=_forward(c.weights,h,x)[1]
        if h=="forecast":
            point=_forecast_point(c,x);truth=y
            persistence=np.asarray([r.vector[11] for r in rows])
            linear=np.clip(persistence+np.asarray([r.vector[14] for r in rows]),0,1)
            report[h]={"cases":len(rows),"mae":float(np.mean(np.abs(point-truth))),
                       "raw_neural_mae":float(np.mean(np.abs(p[:,0]-truth))),
                       "mode":c.forecast_mode,
                       "persistence_mae":float(np.mean(np.abs(persistence-truth))),
                       "linear_mae":float(np.mean(np.abs(linear-truth))),
                       "interval_coverage":float(np.mean(np.abs(point-truth)<=c.radius)),
                       "interval_radius":c.radius}
            continue
        raw=p.argmax(axis=1)
        if h=="source":
            groups={}
            for i,row in enumerate(rows): groups.setdefault(row.group,[]).append(i)
            top=heuristic=lexical=eligible_groups=0
            for ix in groups.values():
                eligible=[i for i in ix if rows[i].eligible]
                if not eligible:continue
                eligible_groups+=1
                k=max(eligible,key=lambda i:p[i,1])
                forbidden+=not rows[k].eligible
                top+=rows[k].target=="RELEVANT"
                heuristic+=rows[max(eligible,key=lambda i:source_rule(rows[i].vector))].target=="RELEVANT"
                lexical+=rows[max(eligible,key=lambda i:rows[i].vector[0])].target=="RELEVANT"
            report[h]={"cases":len(rows),"query_groups":eligible_groups,"top1":top,
                       "hybrid_rule_top1":heuristic,"lexical_top1":lexical,"raw_correct":int((raw==y).sum())}
        else:
            rule=audio_rule if h=="audio" else ui_rule
            report[h]={"cases":len(rows),"raw_correct":int((raw==y).sum()),
                       "rule_correct":sum(rule(r.vector)==r.target for r in rows)}
    return {"heads":report,"forbidden_source_selected":forbidden,"parameters":sum(a.size for a in c.weights.values()),
            "release_authorized":False,"acceptance_credit":False}


def save(c,path):
    path=Path(path)
    if not path.name.endswith(".training.json"): raise ValueError("Private checkpoint suffix required")
    doc={"version":VERSION,"base_digest":c.digest,"weights":{k:v.tolist() for k,v in c.weights.items()},
         "seen":sorted(c.seen),"radius":c.radius,"forecast_mode":c.forecast_mode}
    raw=encode(dict(doc,checksum=sha256(encode(doc)).hexdigest()))
    if len(raw)>MAX_BYTES:raise ValueError("Oversized checkpoint")
    temp=None
    try:
        with NamedTemporaryFile(dir=path.parent,prefix=".hdvia-",delete=False) as f:
            temp=Path(f.name);f.write(raw);f.flush();os.fsync(f.fileno())
        os.link(temp,path)
    finally:
        if temp:temp.unlink(missing_ok=True)


def load(path,base):
    with Path(path).open("rb") as f:raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("Oversized checkpoint")
    try:
        d=json.loads(raw); digest=d.pop("checksum")
        if d["version"]!=VERSION or digest!=sha256(encode(d)).hexdigest():raise ValueError("Invalid checkpoint")
        w={k:np.asarray(v,dtype=np.float32) for k,v in d["weights"].items()}
        if {k:v.shape for k,v in w.items()}!=_shapes() or not all(np.isfinite(a).all() for a in w.values()):
            raise ValueError("Invalid weights")
        seen=d["seen"];r=d["radius"];mode=d["forecast_mode"]
        if (not isinstance(seen,list) or not 1<=len(seen)<=6*MAX_ROWS
                or any(not isinstance(x,str) or len(x)!=64 or any(c not in "0123456789abcdef" for c in x) for x in seen)
                or type(r) not in (float,int) or not 0<=r<=1 or mode not in ("NEURAL_RESIDUAL","LINEAR","PERSISTENCE")):
            raise ValueError("Invalid calibration or history")
        c=Candidate(d["base_digest"],w,frozenset(seen),r,mode);_compatible(base,c);return c
    except (KeyError,TypeError,AttributeError,OverflowError) as exc:raise ValueError("Malformed checkpoint") from exc


def demo_cases(split,repeats=64,*,base):
    """Fresh disjoint fabricated fixtures; no real speech, UI/site or timeseries facts."""
    if split not in ("train","cal","test","train_v2","cal_v2","test_v2") or type(repeats) is not int or not 16<=repeats<=256:
        raise ValueError("Invalid fixture split")
    rng=np.random.default_rng({"train":2301,"cal":4319,"test":9283,"train_v2":12891,"cal_v2":19735,"test_v2":27181}[split])
    _digest(base)
    rows=[]
    def add(head,key,group,context,v,target,eligible=True):
        rows.append(Case(f"{split}-{head}-{key}",f"{split}-{head}-{group}",head,context,tuple(v),target,eligible))
    contexts=("lịch sử làng nghề minh họa","fictional heritage itinerary","ẩm thực địa phương giả lập",
              "sample festival travel plan")
    for i in range(repeats):
        q=contexts[i%4]+" "+sha256(f"{split}-{i}".encode()).hexdigest()[:12]
        # Actual question/title pair encoder; artificial multilingual leads.
        # Upstream scope and rights flags are simulated, not permissions.
        for j,(target,eligible,title,authority,freshness) in enumerate([
            ("RELEVANT",True,contexts[i%4]+" official evidence dossier",.88,.92),
            ("OTHER",True,q+" unrelated promotional landing page",.31,.32),
            ("OTHER",True,"generic miscellaneous reference",.55,.50),
            ("OTHER",False,q+" copied restricted reference",.99,.99)]):
            src=Source(title,f"family-{j}",eligible,eligible,True,
                       float(np.clip(authority+rng.normal(0,.10),0,1)),
                       float(np.clip(freshness+rng.normal(0,.10),0,1)))
            add("source",f"{i}-{j}",i,q,source_features(base,q,src),target,eligible)
        for j,label in enumerate(CLASSES["audio"]):
            t=np.arange(4000)/16000
            freq=rng.uniform(90,340)
            harmonic=np.sin(2*np.pi*freq*t)+.35*np.sin(2*np.pi*2*freq*t)
            if label=="SILENCE": a=rng.normal(0,rng.uniform(.0007,.008),len(t))
            elif label=="CLIPPED": a=np.clip(harmonic*rng.uniform(1.8,4),-1,1)
            elif label=="NOISE": a=np.clip(rng.normal(0,rng.uniform(.08,.28),len(t)),-.98,.98)
            else: a=np.clip(harmonic*rng.uniform(.08,.44)+rng.normal(0,.012,len(t)),-.97,.97)
            add("audio",f"{i}-{j}",f"{i}-{j}","audio diagnostic",audio_features(a,sample_rate=16000),label)
        width=float(rng.choice([360,390,1024,1536]))
        for j,label in enumerate(CLASSES["interface"]):
            content=width;missing=focus=0;contrast=float(rng.uniform(5,12));latency=float(rng.uniform(100,1400))
            if label=="OVERFLOW":content=width*(1+rng.uniform(.03,.65))
            if label=="ACCESSIBILITY":missing=int(rng.integers(1,5))
            if label=="CONTRAST":contrast=float(rng.uniform(1.2,4.3))
            if label=="LATENCY":latency=float(rng.uniform(2600,3900))
            add("interface",f"{i}-{j}",f"{i}-{j}","responsive viewport",
                ui_features(width,content,missing,contrast,latency,focus),label)
        # Simulated normalized temporal observations with trend, cyclic behavior
        # and noise. Entire series belongs to one split; label is next step only.
        t=np.arange(13)
        v=np.clip(rng.uniform(.30,.62)+rng.uniform(-.021,.021)*t+
                  rng.uniform(.03,.18)*np.sin(2*np.pi*t/rng.uniform(6,14)+rng.uniform(0,6.28))+
                  rng.normal(0,.012,13),0,1)
        add("forecast",i,i,"normalized series",forecast_features(v[:12]),float(v[12]))
    return rows
