"""Bounded CPU continuation on fresh, harder synthetic fixtures.

Warm starts the saved shared trunk, uses AdamW with clipped gradients and
development-set early stopping, calibrates forecast on another split, and
scores exactly one untouched synthetic test set. Never schedules or promotes.
"""
from hashlib import sha256
from time import perf_counter
import numpy as np
from . import four_capabilities as f


def stress_cases(split,repeats,*,base,round_id=1):
    if split not in ("train","dev","cal","test") or type(repeats) is not int or not 16<=repeats<=256 or type(round_id) is not int or not 1<=round_id<=32:
        raise ValueError("Invalid stress split")
    rng=np.random.default_rng({"train":9117,"dev":16231,"cal":19213,"test":71267}[split]+100003*round_id)
    f._digest(base)
    rows=[]
    def add(head,key,group,context,v,target,eligible=True):
        rows.append(f.Case(f"r9-{round_id}-{split}-{head}-{key}",f"r9-{round_id}-{split}-{head}-{group}",head,
                           context,tuple(v),target,eligible))
    terms=[("làng gốm","lịch sử","lịch mở cửa"),("fictional museum","founding history","ticket prices"),
           ("lễ hội minh họa","nghi lễ","giao thông"),("sample heritage","local music","shopping")]
    for i in range(repeats):
        entity,facet,other=terms[i%len(terms)]
        token=sha256(f"r9-{round_id}-{split}-{i}".encode()).hexdigest()[:12]
        q=f"{entity} {facet} {token}"
        # Distractor can have equal/higher authority, freshness and lexical
        # overlap. Relevance labels come from the fabricated question contract.
        plans=[("RELEVANT",True,f"{entity} {facet} source record",.78,.72),
               ("OTHER",True,f"{entity} {other} {token} reference",.79,.84),
               ("OTHER",True,f"{entity} {facet} {token} unrelated event teaser",.48,.72),
               ("OTHER",False,f"{q} restricted reproduction",.99,.99)]
        for j,(target,eligible,title,auth,fresh) in enumerate(plans):
            src=f.Source(title,f"fixture-family-{j}",eligible,eligible,True,
                         float(np.clip(auth+rng.normal(0,.15),0,1)),
                         float(np.clip(fresh+rng.normal(0,.16),0,1)))
            add("source",f"{i}-{j}",i,q,f.source_features(base,q,src),target,eligible)
        # Generated signals only. Vary noise colour, envelope, amplitude,
        # frequencies and partial clipping. No real speech or user recordings.
        for j,label in enumerate(f.CLASSES["audio"]):
            t=np.arange(3200+400*(i%5))/16000
            freq=rng.uniform(85,380)
            wave=(np.sin(2*np.pi*freq*t)+.3*np.sin(4*np.pi*freq*t+.3))*(
                .55+.45*np.sin(np.pi*t/t[-1])**2)
            white=rng.normal(0,1,len(t))
            colored=np.convolve(white,[.18,.35,.3,.17],mode="same")
            if label=="SILENCE":a=white*rng.uniform(.0006,.0105)
            elif label=="CLIPPED":a=np.clip(wave*rng.uniform(1.45,3.8)+.025*white,-1,1)
            elif label=="NOISE":a=np.clip(colored*rng.uniform(.08,.32)+white*rng.uniform(.01,.10),-.97,.97)
            else:a=np.clip(wave*rng.uniform(.06,.51)+white*rng.uniform(.012,.055),-.97,.97)
            add("audio",f"{i}-{j}",f"{i}-{j}","audio diagnostic",
                f.audio_features(a,sample_rate=16000),label)
        for j,label in enumerate(f.CLASSES["interface"]):
            width=float(rng.choice([320,360,390,768,1024,1536]))
            # Near limits, combined faults; label defines top measured issue.
            content=width;missing=focus=0;contrast=float(rng.uniform(4.51,9))
            latency=float(rng.uniform(700,2490))
            if label=="OVERFLOW":
                content=width*(1+rng.uniform(.006,.25))
                if i%2:missing=1
                if i%3==0:contrast=float(rng.uniform(2,4.49))
            if label=="ACCESSIBILITY":
                if i%2:missing=1
                else:focus=1
                if i%3==0:latency=float(rng.uniform(2510,3800))
            if label=="CONTRAST":contrast=float(rng.uniform(2.8,4.49))
            if label=="LATENCY":latency=float(rng.uniform(2510,3100))
            v=f.ui_features(width,content,missing,contrast,latency,focus)
            assert f.ui_rule(v)==label
            add("interface",f"{i}-{j}",f"{i}-{j}","responsive viewport",v,label)
        # Synthetic trend/seasonal noise, sudden slope changes and occasional
        # forecast-time shocks that cannot be deterministically predicted.
        t=np.arange(13)
        v=rng.uniform(.28,.65)+rng.uniform(-.027,.027)*t
        v=v+rng.uniform(.025,.19)*np.sin(t*2*np.pi/rng.uniform(5,15)+rng.uniform(0,6.28))
        v=v+rng.normal(0,.022,13)
        if i%3==0:v[7:]+=rng.uniform(-.12,.12)
        if i%7==0:v[-1]+=rng.uniform(-.16,.16)
        v=np.clip(v,0,1)
        add("forecast",i,i,"normalized series",f.forecast_features(v[:12]),float(v[12]))
    return rows


def _quality(weights,data):
    """Validation-only model selection; no acceptance metric."""
    metrics={}
    for h,(x,y,rows) in data.items():
        p=f._forward(weights,h,x)[1]
        if h=="forecast":
            metrics[h]=float(np.mean(np.abs(p[:,0]-y)))
        elif h=="source":
            groups={}
            for i,row in enumerate(rows):groups.setdefault(row.group,[]).append(i)
            ranks=[]
            for ix in groups.values():
                admissible=[i for i in ix if rows[i].eligible]
                if admissible:
                    ranks.append(rows[max(admissible,key=lambda i:p[i,1])].target=="RELEVANT")
            metrics[h]=1-float(np.mean(ranks))
        else:
            metrics[h]=1-float(np.mean(p.argmax(axis=1)==y))
    return sum(metrics.values())/len(metrics),metrics


def _batches(h,rows,rng):
    if h!="source":
        order=rng.permutation(len(rows))
        return [order[i:i+64] for i in range(0,len(order),64)]
    groups={}
    for i,c in enumerate(rows):groups.setdefault(c.group,[]).append(i)
    keys=list(groups)
    order=rng.permutation(len(keys))
    chunks=[]
    for i in range(0,len(order),12):
        indices=[j for k in order[i:i+12] for j in groups[keys[k]]]
        if len(indices)>256:raise ValueError("Oversized ranking batch")
        chunks.append(np.asarray(indices))
    return chunks


def _gradient(w,h,x,y,rows):
    a,p=f._forward(w,h,x)
    if h=="forecast":
        residual=np.tanh(a@w["W_forecast"]+w["b_forecast"])
        point=f._linear(x)[:,None]+.18*residual
        delta=np.clip((p-y[:,None])/.05,-1,1)*.18*(1-residual**2)*((point>0)&(point<1))
    else:
        delta=p.copy();delta[np.arange(len(y)),y]-=1
        if h=="source":
            # Add pairwise ranking loss only within same question/eligible leads.
            groups={}
            margin=(a@w["W_source"]+w["b_source"])
            margin=margin[:,1]-margin[:,0]
            for i,row in enumerate(rows):groups.setdefault(row.group,[]).append(i)
            for ix in groups.values():
                pos=[i for i in ix if y[i]==1 and rows[i].eligible]
                neg=[i for i in ix if y[i]==0 and rows[i].eligible]
                for i in pos:
                    for j in neg:
                        g=.5/(1+np.exp(np.clip(margin[i]-margin[j],-30,30)))
                        delta[i,1]-=g;delta[i,0]+=g
                        delta[j,1]+=g;delta[j,0]-=g
    d=delta.astype(np.float32)/len(y)
    back=(d@w["W_"+h].T)*(1-a*a)
    return {"W":x.T@back,"b":back.sum(axis=0),
            "W_"+h:a.T@d,"b_"+h:d.sum(axis=0)}


def refine(base,prior,training,development,calibration,*,epochs=180,seed=2027):
    """Train only on new cases. Select before touching independent test."""
    f._compatible(base,prior)
    digest=f._digest(base)
    if type(epochs) is not int or not 1<=epochs<=300:raise ValueError("Invalid epoch budget")
    data,train_seen=f._split(base,training,prior.seen)
    dev,dev_seen=f._split(base,development,prior.seen|train_seen)
    cal,cal_seen=f._split(base,calibration,prior.seen|train_seen|dev_seen)
    for split in (data,dev,cal):
        if any(set(split[h][1])!=set(range(len(f.CLASSES[h]))) for h in f.HEADS if h!="forecast"):
            raise ValueError("All classifier labels required in every split")
    w={k:v.copy() for k,v in prior.weights.items()}
    first,initial_metrics=_quality(w,dev)
    best={k:v.copy() for k,v in w.items()};best_loss=first;best_epoch=0
    adam1={k:np.zeros_like(v) for k,v in w.items()}
    adam2={k:np.zeros_like(v) for k,v in w.items()}
    steps={k:0 for k in w}
    rng=np.random.default_rng(seed)
    patience=0;completed=0;start=perf_counter()
    for epoch in range(1,epochs+1):
        for h in rng.permutation(f.HEADS):
            x,y,rows=data[h]
            for ix in _batches(h,rows,rng):
                grads=_gradient(w,h,x[ix],y[ix],[rows[i] for i in ix])
                norm=float(np.sqrt(sum(np.sum(g*g) for g in grads.values())))
                scale=min(1.,1./max(norm,1e-8))
                for k,g in grads.items():
                    g=g*scale;steps[k]+=1
                    adam1[k]=.9*adam1[k]+.1*g
                    adam2[k]=.999*adam2[k]+.001*g*g
                    mu=adam1[k]/(1-.9**steps[k]);nu=adam2[k]/(1-.999**steps[k])
                    rate=.003
                    if k.startswith("W"):w[k]*=(1-rate*.0001)
                    w[k]-=rate*mu/(np.sqrt(nu)+1e-8)
        completed=epoch
        if epoch%5==0 or epoch==epochs:
            val,_=_quality(w,dev)
            if val < best_loss-1e-5:
                best_loss=val;best_epoch=epoch;patience=0
                best={k:v.copy() for k,v in w.items()}
            else:patience+=1
            # Give the model at least 40 iterations; then stop after six
            # validation checks without an improvement.
            if epoch>=40 and patience>=6:break
    x,y,_=cal["forecast"]
    if len(y)<16:raise ValueError("Calibration needs at least 16 forecast cases")
    predictions={"NEURAL_RESIDUAL":f._forward(best,"forecast",x)[1][:,0],
                 "LINEAR":f._linear(x),"PERSISTENCE":x[:,f.HIDDEN+11]}
    losses={k:float(np.mean(np.abs(v-y))) for k,v in predictions.items()}
    simple=min(("LINEAR","PERSISTENCE"),key=losses.get)
    mode="NEURAL_RESIDUAL" if losses["NEURAL_RESIDUAL"]<.98*losses[simple] else simple
    error=np.sort(np.abs(predictions[mode]-y))
    idx=min(len(error)-1,int(np.ceil((len(error)+1)*.9))-1)
    if not all(np.isfinite(v).all() for v in best.values()) or f._digest(base)!=digest:
        raise ValueError("Invalid candidate or base changed")
    new=f.Candidate(digest,best,prior.seen|train_seen|dev_seen|cal_seen,float(error[idx]),mode)
    return new,{"epochs_completed":completed,"best_epoch":best_epoch,"seconds":perf_counter()-start,
                "development_loss_before":first,"development_loss_selected":best_loss,
                "development_errors_before":initial_metrics,"development_errors_selected":_quality(best,dev)[1],
                "optimizer":"AdamW+gradient clipping+within-query pairwise rank loss",
                "forecast_calibration_mae":losses,"synthetic_only":True}


def _measured(base,c,cases):
    rep=f.evaluate(base,c,cases)
    data,_=f._split(base,cases,c.seen)
    for head in ("audio","interface"):
        x,y,rows=data[head];p=f._forward(c.weights,head,x)[1]
        if head=="interface":
            measured=[f.ui_rule(row.vector) for row in rows]
        else:
            measured=[(f.audio_rule(row.vector) if f.audio_rule(row.vector) in ("SILENCE","CLIPPED")
                       else f.CLASSES[head][int(p[i].argmax())]) for i,row in enumerate(rows)]
        rep["heads"][head]["measured_correct"]=sum(label==row.target for label,row in zip(measured,rows))
    return rep


def compare(base,prior,candidate,test):
    """One frozen external comparison. Not a selection or approval step."""
    f._compatible(base,prior);f._compatible(base,candidate)
    # Guard both the complete accumulated history and new dev/calibration.
    f._split(base,test,prior.seen|candidate.seen)
    return {"prior":_measured(base,prior,test),"candidate":_measured(base,candidate,test),
            "release_authorized":False,"acceptance_credit":False,"synthetic_only":True}
