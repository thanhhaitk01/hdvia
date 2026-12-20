"""Internal, read-only inventory: identity coverage is not verified knowledge."""
import argparse
import json
import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from pathlib import Path
from collections import Counter, defaultdict
from destination_catalog import DESTINATIONS
from coverage_registry import RECOGNIZED_PLACES
from knowledge_layer import exact_place_claims, knowledge_read_scope

FIELDS=("overview","history","culture","food","highlights")
def inventory():
    # This is one read-only inventory, not thousands of independent answers.
    # Pin the existing committed ledger view for all exact-name lookups;
    # the scope is released before subsequent research or writes.
    with knowledge_read_scope():
        return _inventory()


def _inventory():
    names=defaultdict(set)
    errors=[]
    slugs=Counter(str(d.get("slug") or "") for d in DESTINATIONS)
    for slug,n in slugs.items():
        if not slug or n>1: errors.append("missing_or_duplicate_catalog_slug:"+slug)
    for alias,row in RECOGNIZED_PLACES.items():
        if not row.get("name"): errors.append("missing_identity:"+alias); continue
        key=(row["name"],row.get("admin_unit") or row.get("province") or "",row.get("kind") or "")
        names[key].add(alias)
    catalog_by_name={d["name"]:d for d in DESTINATIONS}
    gaps=[]
    totals=Counter()
    for (name,province,kind),aliases in sorted(names.items()):
        cat=catalog_by_name.get(name) or {}
        fields=[field for field in FIELDS if cat.get(field)]
        # The legacy reader uses exact names; same-name entities are not
        # certified by this inventory and must be reviewed separately.
        matches=exact_place_claims([name])
        sourced=[m for m in matches if m.get("source_urls") or m.get("sources") or m.get("provenance")]
        totals["identities"]+=1
        if fields: totals["catalog_profiles"]+=1
        if sourced: totals["exact_name_source_claims"]+=1
        if not fields and not sourced: totals["name_only"]+=1
        if len(fields)<len(FIELDS) or not sourced:
            gaps.append({"name":name,"province":province,"kind":kind,"aliases":len(aliases),
                         "missing_catalog_fields":[x for x in FIELDS if x not in fields],
                         "has_source_claims":bool(sourced),"status":"REVIEW_REQUIRED"})
    return {"counts":dict(totals),"gaps":gaps,"errors":errors,
            "limitations":"Read-only legacy registry/name coverage; not a complete POI census, identity validation or fact acceptance."}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--check",action="store_true")
    p.add_argument("--output")
    args=p.parse_args()
    if args.check and not args.output:
        slugs=[d.get("slug") for d in DESTINATIONS]
        assert all(slugs) and len(slugs)==len(set(slugs)), "Invalid destination catalog slugs"
        assert all(d.get("name") and isinstance(d.get("highlights",[]),list) for d in DESTINATIONS), "Invalid catalog schema"
        print("Destination catalog import/schema passed.")
        raise SystemExit(0)
    report=inventory()
    if args.output:
        out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"counts":report["counts"],"errors":report["errors"]},ensure_ascii=False))
    if args.check and report["errors"]: raise SystemExit(1)
