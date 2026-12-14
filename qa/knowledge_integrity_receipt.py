"""Generate a commit-scoped receipt in the existing isolated CI artifact."""
import json
import os
from pathlib import Path
from knowledge_claims import read_packaged_ledger
from knowledge_integrity import integrity_summary, inclusion_proof, verify_inclusion

def main():
    rows=read_packaged_ledger("data/warehouse/validated_knowledge.jsonl")
    summary=integrity_summary(rows)
    sample=sorted({0,len(rows)//2,len(rows)-1})
    for index in sample:
        if not verify_inclusion(rows[index],index=index,count=len(rows),
                                proof=inclusion_proof(rows,index),
                                trusted_root=summary["merkle_root"]):
            raise RuntimeError("Packaged ledger Merkle self-check failed")
    result={**summary,"target_sha":os.environ["GITHUB_SHA"],
            "scope":"PACKAGED_LEDGER_ORDERED_HISTORY",
            "self_checked_leaves":len(sample),
            "comparison_to_prior_trusted_root":"NOT_PERFORMED"}
    path=Path("performance-evidence/knowledge-integrity.json")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print("KNOWLEDGE_INTEGRITY "+json.dumps(result,sort_keys=True))

if __name__=="__main__":
    main()
