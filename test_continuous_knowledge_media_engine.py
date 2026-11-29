import json
import tempfile
from pathlib import Path
import importlib.util

ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('ckm',ROOT/'continuous_knowledge_media_engine.py')
ckm=importlib.util.module_from_spec(spec); spec.loader.exec_module(ckm)

def test_candidate_selection_is_provenance_first():
    good={"source_id":"wikimedia_vi","source":"https://vi.wikipedia.org/wiki/X","title":"Điểm X","target":"X","content":""*0+"Một nội dung có độ dài đủ để vượt qua ngưỡng kiểm tra nguồn mở của HDVIA và được giữ lại dưới dạng tham chiếu hoạt động."}
    bad={"source_id":"unknown","title":"X","target":"X","content":"Nội dung đủ dài nhưng nguồn không nằm trong chính sách tự động."}
    assert ckm.candidate_to_knowledge(good)["status"] == "ACTIVE"
    assert ckm.candidate_to_knowledge(bad) is None

def test_merge_is_idempotent():
    rows=[{"knowledge_id":"kn:1","title":"A"}]
    out,changed=ckm.merge_by_id(rows,[{"knowledge_id":"kn:1","title":"A"}],"knowledge_id")
    assert changed==0 and len(out)==1

def test_fingerprint_changes_are_detectable():
    a={"title":"A","content":"one"}; b={"title":"A","content":"two"}
    assert ckm.fp(a)!=ckm.fp(b)
