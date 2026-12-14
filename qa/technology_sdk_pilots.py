"""Isolated SDK pilots for Vietnamese segmentation, Ragas and C2PA.
Only fixed public place labels and synthetic media. No user data, API models,
credential issuance, production changes or source publication.
"""
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

def _ragas():
    from ragas.metrics.collections import ExactMatch
    from knowledge_recognition import recognize
    metric=ExactMatch()
    samples=[("Hội An","dst:hoi-an"),("Mỹ Sơn","dst:my-son")]
    scores=[]
    for name,expected in samples:
        r=recognize(name)
        ids=[e.get("entity_id") for e in r.get("entities",[]) if isinstance(e,dict)]
        actual=ids[0] if len(ids)==1 and isinstance(ids[0],str) else "UNRESOLVED"
        score=float(metric.score(reference=expected,response=actual).value)
        if score not in (0.0,1.0):
            raise ValueError("Unexpected exact-match result")
        scores.append({"subject":name,"expected":expected,"actual":actual,"score":score})
    if float(metric.score(reference="dst:hoi-an",response="dst:my-son").value)!=0.0:
        raise RuntimeError("Wrong entity not rejected by exact-match metric")
    if float(metric.score(reference="dst:hoi-an",response="dst:hoi-an").value)!=1.0:
        raise RuntimeError("Exact-match positive control failed")
    return {"scope":"NON_LLM_ENTITY_EXACT_MATCH_ONLY","scores":scores,
            "faithfulness_evaluated":False,"formal_score_delta":0}

def _png():
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",2,2,8,2,0,0,0))+
            chunk(b"IDAT",zlib.compress(b"\x00\xff\x00\x00\x00\xff\x00"*2))+chunk(b"IEND",b""))

def _c2pa():
    import c2pa
    from knowledge_integrity import content_digest
    raw=_png()
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"synthetic.png"
        path.write_bytes(raw)
        try:
            with c2pa.Reader(str(path)) as reader:
                value=json.loads(reader.json())
            if value.get("active_manifest") or value.get("manifests"):
                raise RuntimeError("Unsigned synthetic asset unexpectedly has a manifest")
        except c2pa.C2paError.ManifestNotFound:
            pass
    return {"scope":"SDK_UNSIGNED_SYNTHETIC_ASSET_NEGATIVE_CONTROL","sha256":content_digest(raw),
            "manifest_present":False,"signature_trusted":False,"identity_verified":False,
            "reuse_verified":False,"signed_asset_validation_performed":False}

def _vncore(root):
    root=Path(root).resolve()
    jar=root/"VnCoreNLP-1.2.jar"
    if not jar.is_file() or not (root/"models"/"wordsegmenter").is_dir():
        raise ValueError("Missing pinned upstream segmentation package")
    lines=["Hội An có nhiều di tích kiến trúc.","Du khách tham quan Mỹ Sơn."]
    with tempfile.TemporaryDirectory() as tmp:
        inp=Path(tmp)/"input.txt";out=Path(tmp)/"output.txt"
        inp.write_text("\n".join(lines)+"\n",encoding="utf-8")
        started=time.monotonic()
        subprocess.run(["java","-Xmx2g","-jar",str(jar),"-fin",str(inp),
                        "-fout",str(out),"-annotators","wseg"],cwd=root,
                       check=True,timeout=90,capture_output=True)
        result=out.read_text(encoding="utf-8")
        if not result.strip() or len(result)>5000:
            raise RuntimeError("Invalid segmentation output")
        # This is an execution smoke test, not an NER/segmentation accuracy score.
        if not all(term in result.replace("_"," ") for term in ("Hội An","Mỹ Sơn")):
            raise RuntimeError("Fixed place labels not preserved")
        return {"scope":"PINNED_VNCORENLP_WORD_SEGMENTATION_SMOKE",
                "upstream_commit":"62bbc58fe5d113c898eae112656be97dcf50b3a0",
                "input_lines":len(lines),"elapsed_ms":round((time.monotonic()-started)*1000,2),
                "heap_limit_mb":2048,"output":result.strip(),
                "production_import":False,"ner_accuracy_measured":False}

def main():
    kind=sys.argv[1]
    if kind=="ragas": value=_ragas()
    elif kind=="c2pa": value=_c2pa()
    elif kind=="vncore": value=_vncore(sys.argv[2])
    else: raise ValueError("Unknown pilot")
    report={**value,"target_sha":os.environ["GITHUB_SHA"],"paid_model_calls":0,
            "publication_authorized":False,"release_authorized":False}
    root=Path("technology-evidence");root.mkdir(exist_ok=True)
    (root/(kind+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("TECHNOLOGY_PILOT "+json.dumps(report,ensure_ascii=False))

if __name__=="__main__":
    main()
