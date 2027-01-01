"""Stage pinned OCR assets at build time; no application or document requests."""
from pathlib import Path, PurePosixPath
import json, shutil, subprocess, tarfile, tempfile

ROOT=Path(__file__).resolve().parents[1]
PACKAGES=[("tesseract.js@7.0.0","tesseract"),("tesseract.js-core@7.0.0","core"),("@tesseract.js-data/vie@1.0.0","vie"),("@tesseract.js-data/eng@1.0.0","eng"),("pdfjs-dist@6.5.438","pdf")]

def select(path,role):
    p=PurePosixPath(path)
    if not p.parts or p.parts[0]!="package" or ".." in p.parts: return None
    rel=PurePosixPath(*p.parts[1:]); name=rel.name
    if name.upper() in {"LICENSE","LICENSE.MD","LICENSE.TXT","NOTICE","NOTICE.TXT","COPYING"} and len(rel.parts)==1: return PurePosixPath("licenses",role,name)
    if role=="tesseract" and str(rel) in {"dist/tesseract.min.js","dist/worker.min.js"}: return PurePosixPath(name)
    if role=="core" and len(rel.parts)==1 and name.startswith("tesseract-core") and name.endswith((".wasm",".wasm.js")): return PurePosixPath("core",name)
    if role in {"vie","eng"} and str(rel)==f"4.0.0_best_int/{role}.traineddata.gz": return PurePosixPath("lang",name)
    if role=="pdf":
        if str(rel) in {"legacy/build/pdf.mjs","legacy/build/pdf.worker.mjs"}: return PurePosixPath("pdf",name)
        if rel.parts and rel.parts[0] in {"cmaps","standard_fonts","wasm"}: return PurePosixPath("pdf",rel)
    return None

def main():
    with tempfile.TemporaryDirectory(prefix="hdvia-ocr-build-") as temp:
        tmp=Path(temp); stage=tmp/"assets"; stage.mkdir()
        for spec,role in PACKAGES:
            info=json.loads(subprocess.check_output(["npm","pack",spec,"--ignore-scripts","--json","--pack-destination",str(tmp)],timeout=180,text=True))
            if not info or not info[0].get("integrity"): raise RuntimeError(f"Missing package integrity: {spec}")
            archive=tmp/Path(info[0]["filename"]).name
            with tarfile.open(archive,"r:gz") as tar:
                for m in tar:
                    dest=select(m.name,role)
                    if not dest: continue
                    if not m.isfile() or m.size>32*1024*1024: raise RuntimeError(f"Unexpected asset: {m.name}")
                    out=stage/Path(str(dest));out.parent.mkdir(parents=True,exist_ok=True)
                    if out.exists(): raise RuntimeError(f"Duplicate asset: {dest}")
                    with tar.extractfile(m) as src,out.open("wb") as dst: shutil.copyfileobj(src,dst)
        required=["tesseract.min.js","worker.min.js","core/tesseract-core-lstm.wasm.js","lang/vie.traineddata.gz","lang/eng.traineddata.gz","pdf/pdf.mjs","pdf/pdf.worker.mjs"]
        if any(not (stage/p).is_file() or not (stage/p).stat().st_size for p in required) or not list((stage/"core").glob("*.wasm.js")): raise RuntimeError("Missing pinned OCR assets")
        dest=ROOT/"static"/"ocr"/"v1"
        if dest.exists(): shutil.rmtree(dest)
        dest.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(stage,dest)
        print("OCR asset staging succeeded.")
if __name__=="__main__": main()
