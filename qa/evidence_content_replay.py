"""Offline content-addressed storage pilot over retained compact observations.

Use a disposable directory, never production storage. Preserve every source
row and do not export excerpts. Savings count canonical payload bytes only,
not filesystem, indexes, attribution, or total database size.
"""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from evidence_content import excerpt_bytes, valid_content_binding
from knowledge_integrity import content_digest

def replay(rows, directory):
    root=Path(directory)
    total=unique=0
    count=0
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or "value_excerpt" not in row or not valid_content_binding(row):
            raise ValueError("Invalid retained candidate content")
        raw=excerpt_bytes(row["value_excerpt"])
        digest=content_digest(raw)
        target=root/digest
        total+=len(raw)
        count+=1
        if digest not in seen:
            with target.open("xb") as stream:
                stream.write(raw)
            seen.add(digest)
            unique+=len(raw)
        retained=target.read_bytes()
        if retained!=raw or content_digest(retained)!=digest:
            raise ValueError("Content object integrity mismatch")
    return {"candidate_rows":count,"unique_objects":len(seen),
            "duplicate_payload_occurrences":count-len(seen),
            "canonical_payload_bytes":total,"unique_payload_bytes":unique,
            "potential_payload_bytes_saved":total-unique,
            "source_rows_preserved":True,"full_documents_acquired":0,
            "publication_authorized":False,"external_calls":0,
            "scope":"DISPOSABLE_COMPACT_EVIDENCE_STORAGE_ONLY"}

def main():
    path=Path("data/warehouse/research_evidence_candidates.jsonl")
    rows=[json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    with TemporaryDirectory() as root:
        report=replay(rows,root)
    report["target_sha"]=os.environ["GITHUB_SHA"]
    out=Path("performance-evidence/evidence-content-replay.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print("EVIDENCE_CONTENT_REPLAY "+json.dumps(report,sort_keys=True))

if __name__=="__main__":
    main()
