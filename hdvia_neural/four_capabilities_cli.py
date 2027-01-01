"""Run controlled CPU training and held-out comparison with optional local UI QA.

python -m hdvia_neural.four_capabilities_cli --base /private/best.npz --out /private/new-run
"""
import argparse
import json
from pathlib import Path
from time import perf_counter

from . import four_capabilities as f
from ._checkpoint import checksum, load_checkpoint


def browser_fixtures(base,candidate):
    """Use real Chromium measurements on original local fixture pages only."""
    from playwright.sync_api import sync_playwright
    import shutil
    executable=shutil.which("chromium") or shutil.which("google-chrome")
    if not executable:
        raise RuntimeError("Local Chromium is required for fixture replay")
    fixtures=[
        ("OK","<button aria-label='Proceed'>Proceed</button>","width:100%;color:#111;background:#fff"),
        ("OVERFLOW","<div style='width:2100px'>Example content</div>","width:100%;color:#111;background:#fff"),
        ("ACCESSIBILITY","<button></button>","width:100%;color:#111;background:#fff"),
        ("CONTRAST","<p>Example content</p>","width:100%;color:#aaa;background:#fff"),
    ]
    results=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=executable,headless=True,args=["--disable-dev-shm-usage"])
        try:
            for width in (390,1536):
                page=browser.new_page(viewport={"width":width,"height":800})
                page.route("**/*",lambda route:route.abort())
                for expected,body,style in fixtures:
                    page.set_content(f"<html><body style='margin:0;{style}'>{body}</body></html>")
                    metrics=page.evaluate(r"""() => {
                        const rgb = s => s.match(/\d+/g).slice(0,3).map(Number);
                        const l = c => c.map(x => x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4)
                            .reduce((a,x,i)=>a+x*[.2126,.7152,.0722][i],0);
                        const style=getComputedStyle(document.body);
                        const x=l(rgb(style.color)), y=l(rgb(style.backgroundColor));
                        const contrast=(Math.max(x,y)+.05)/(Math.min(x,y)+.05);
                        const unlabeled=[...document.querySelectorAll('button')].filter(b=>
                            !b.textContent.trim()&&!b.getAttribute('aria-label')).length;
                        return [innerWidth,document.documentElement.scrollWidth,unlabeled,contrast,0,0];
                    }""")
                    out=f.diagnose_interface(base,candidate,"responsive viewport",metrics)
                    results.append({"viewport":width,"expected":expected,"actual":out["diagnosis"],
                                    "raw":out["raw_diagnosis"],"passed":out["diagnosis"]==expected,
                                    "modify_authorized":False})
                page.close()
        finally:
            browser.close()
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--epochs",type=int,default=100)
    parser.add_argument("--browser-fixtures",action="store_true")
    args=parser.parse_args()
    if args.out.exists():raise FileExistsError("Use a new private output directory")
    base=load_checkpoint(args.base)
    before=checksum(base.arrays,base.meta)
    a,b,c=[f.demo_cases(s,128 if s=="train_v2" else 64,base=base) for s in ("train_v2","cal_v2","test_v2")]
    start=perf_counter()
    candidate=f.fit(base,a,b,epochs=args.epochs)
    seconds=perf_counter()-start
    report=f.evaluate(base,candidate,c)
    if args.browser_fixtures:
        try:
            report["browser_fixtures"]=browser_fixtures(base,candidate)
            report["browser_status"]="COMPLETED_LOCAL_FIXTURES"
        except (ImportError, RuntimeError, OSError) as exc:
            report["browser_status"]="UNAVAILABLE"
            report["browser_error_type"]=type(exc).__name__
            report["browser_fixtures"]=[]
        except Exception as exc:
            from playwright.sync_api import Error as PlaywrightError
            if not isinstance(exc, PlaywrightError):
                raise
            report["browser_status"]="UNAVAILABLE"
            report["browser_error_type"]=type(exc).__name__
            report["browser_fixtures"]=[]
    else:
        report["browser_status"]="NOT_REQUESTED"
    report.update({"cpu_seconds":seconds,"train_cases":len(a),"calibration_cases":len(b),
                   "test_cases":len(c),"base_unchanged":before==checksum(base.arrays,base.meta),
                   "epochs":args.epochs,"synthetic_only":True,"provider_calls":0,"warehouse_writes":0})
    args.out.mkdir(mode=0o700,parents=False,exist_ok=False)
    f.save(candidate,args.out/"four.training.json")
    output=json.dumps(report,indent=2,allow_nan=False)
    (args.out/"report.training.json").write_text(output+"\n")
    print(output)


if __name__=="__main__":
    main()
