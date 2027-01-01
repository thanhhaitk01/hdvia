"""Bounded CPU continuation; no repeated held-out tuning or production activation."""
import argparse
import json
from pathlib import Path
from hashlib import sha256
from . import four_capabilities as f, four_refinement as r
from ._checkpoint import load_checkpoint, checksum


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",type=Path,required=True)
    parser.add_argument("--prior",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--rounds",type=int,choices=(1,2,3),default=3)
    parser.add_argument("--epochs",type=int,default=180)
    parser.add_argument("--first-round-id",type=int,default=1)
    args=parser.parse_args()
    if args.out.exists():raise FileExistsError("Use fresh private output")
    if not 1<=args.first_round_id<=28:raise ValueError("Invalid first round ID")
    base=load_checkpoint(args.base)
    old=f.load(args.prior,base)
    prior_hash=sha256(args.prior.read_bytes()).hexdigest()
    frozen=checksum(base.arrays,base.meta)
    args.out.mkdir(mode=0o700,parents=False,exist_ok=False)
    current=old;history=[]
    for round_id in range(args.first_round_id,args.first_round_id+args.rounds):
        train,dev,cal=[r.stress_cases(s,160 if s=="train" else 96,base=base,round_id=round_id)
                       for s in ("train","dev","cal")]
        current,info=r.refine(base,current,train,dev,cal,epochs=args.epochs,seed=2027+round_id)
        record={**info,"round_id":round_id,"training_cases":len(train),"development_cases":len(dev),
                "calibration_cases":len(cal)}
        history.append(record)
        f.save(current,args.out/f"round-{round_id}.training.json")
        print(json.dumps({"round_complete":record},allow_nan=False),flush=True)
        errors=info["development_errors_selected"]
        if all(errors[h]==0 for h in ("source","audio","interface")):
            break
    # Not accessed before finishing all model-selection rounds.
    test=r.stress_cases("test",128,base=base,round_id=args.first_round_id+args.rounds)
    selected=f.load(args.out/f"round-{history[-1]['round_id']}.training.json",base)
    measured=r.compare(base,old,selected,test)
    if checksum(base.arrays,base.meta)!=frozen or sha256(args.prior.read_bytes()).hexdigest()!=prior_hash:
        raise ValueError("Frozen base or original checkpoint changed")
    f.save(selected,args.out/"selected.training.json")
    report={**measured,"rounds":history,"rounds_completed":len(history),"test_cases":len(test),
            "test_round_id":args.first_round_id+args.rounds,
            "training_cases":sum(row["training_cases"] for row in history),
            "development_cases":sum(row["development_cases"] for row in history),
            "calibration_cases":sum(row["calibration_cases"] for row in history),
            "base_unchanged":True,"prior_unchanged":True,
            "provider_calls":0,"warehouse_writes":0,
            "stop_reason":"DEV_CLASSIFICATION_TARGET_REACHED" if all(
                history[-1]["development_errors_selected"][h]==0 for h in ("source","audio","interface"))
                else "BOUNDED_ROUND_LIMIT",
            "operational_status":"OFFLINE_SHADOW_ONLY"}
    output=json.dumps(report,indent=2,allow_nan=False)
    (args.out/"report.training.json").write_text(output+"\n")
    print(output,flush=True)


if __name__=="__main__":
    main()
