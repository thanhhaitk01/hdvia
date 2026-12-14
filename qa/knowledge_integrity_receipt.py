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
    # Retained baseline observed in the successful isolated CI job
    # 151341194399, bound to its actual checkout (a PR merge SHA).
    # Repository-pinned reference only; not an independently signed root.
    from knowledge_integrity import merkle_root
    baseline_count=10
    baseline_root="d586aa7abcb37b18e02931f868f701aff4f8cc065694d2eaa2567ef39432d172"
    if len(rows)<baseline_count or merkle_root(rows[:baseline_count])!=baseline_root:
        raise RuntimeError("Packaged ledger differs from retained baseline prefix; review required")
    result={**summary,"target_sha":os.environ["GITHUB_SHA"],
            "scope":"PACKAGED_LEDGER_ORDERED_HISTORY",
            "self_checked_leaves":len(sample),
            "comparison_to_prior_trusted_root":"NOT_PERFORMED",
            "repository_baseline_prefix":"MATCH",
            "baseline_record_count":baseline_count,
            "baseline_root":baseline_root,
            "baseline_checkout_sha":"e66b97c2900f6f6f014b9f12442072095006ae90",
            "baseline_ci_job":151341194399}
    path=Path("performance-evidence/knowledge-integrity.json")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print("KNOWLEDGE_INTEGRITY "+json.dumps(result,sort_keys=True))

if __name__=="__main__":
    main()
