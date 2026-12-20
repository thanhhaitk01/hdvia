"""Prepare the integration in a reviewed local checkout; never commits/deploys."""
import argparse
import hashlib
import pathlib
import shutil
import subprocess

BASE='add97841e9f56e7e16a6c3d76e1eff95e3155a47'
ANCHOR='            selected=tasks[-1]["recognition_gap_key"] if tasks else cursor\n'
INSERT='''            from qa.unified_learning_handoff import handoff
            from qa.unified_learning_handoff import process_inventory
            from vercel_process_routing import ROUTES
            learning_handoff=handoff(tasks,result,store,orch.completion_ledger,
                                     sha=sha,prior=prior.get("learning_handoff"))
'''
REPORT='                    "quality_gaps_closed":0,"publication_authorized":False}\n'
REPLACEMENT='''                    "quality_gaps_closed":0,"publication_authorized":False,
                    "handoff_revision":(checkpoint["revision"] if checkpoint else 0)+1,
                    "learning_handoff":learning_handoff,
                    "process_inventory":process_inventory(ROUTES)}
'''

def updated_source(source):
    if source.count(ANCHOR)!=1 or source.count(REPORT)!=1 or 'learning_handoff=handoff' in source:
        raise ValueError('Unexpected worker version or already integrated')
    return source.replace(ANCHOR,INSERT+ANCHOR).replace(REPORT,REPLACEMENT)


WORKFLOW_PATH='.github/workflows/hdvia-continuous-self-qa.yml'
WORKFLOW_ANCHOR='        run: python -m qa.preview_unified_cycle\n'
WORKFLOW_REPLACEMENT='        run: python -m qa.unified_cycle_pair\n'
EXPECTED_BLOBS={'qa/preview_unified_cycle.py':'dda721d0a2e1f9e1c2c8515fd4e79695744d4766',
                WORKFLOW_PATH:'6c415bfcab2752d8176181c47f945b0313b03f4c'}


def git_blob(raw):
    return hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()


def updated_workflow(source):
    if source.count(WORKFLOW_ANCHOR)!=1 or 'run: python -m qa.unified_cycle_pair' in source:
        raise ValueError('Unexpected QA workflow or already integrated')
    return source.replace(WORKFLOW_ANCHOR,WORKFLOW_REPLACEMENT)


def main():
    p=argparse.ArgumentParser(); p.add_argument('checkout',type=pathlib.Path); args=p.parse_args()
    root=args.checkout.resolve()
    sha=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    if sha!=BASE: raise SystemExit('Exact reviewed commit required')
    source=root/'qa/preview_unified_cycle.py'
    workflow=root/WORKFLOW_PATH
    for name,expected in EXPECTED_BLOBS.items():
        if git_blob((root/name).read_bytes())!=expected:
            raise SystemExit('Reviewed source differs: '+name)
    additions=['qa/unified_learning_handoff.py','qa/unified_review_feedback.py','qa/unified_cycle_pair.py']
    if any((root/name).exists() for name in additions):
        raise SystemExit('Refuse to overwrite existing handoff or independent QA runner')
    new=updated_source(source.read_text(encoding='utf8'))
    new_workflow=updated_workflow(workflow.read_text(encoding='utf8'))
    compile(new,str(source),'exec')
    for name in additions:
        candidate=pathlib.Path(__file__).parent/name
        compile(candidate.read_text(encoding='utf8'),str(candidate),'exec')
    for name in additions:
        shutil.copyfile(pathlib.Path(__file__).parent/name,root/name)
    source.write_text(new,encoding='utf8')
    workflow.write_text(new_workflow,encoding='utf8')
    print('Prepared local candidate; no commit, deployment or QA execution.')

if __name__=='__main__': main()
