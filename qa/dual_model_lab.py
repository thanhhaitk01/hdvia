"""Offline public-question lab: compare independent model proposals against a frozen key.
No credentials, provider calls, live user input, runtime writes or publication.
Selection checks measure retrieval against a curated key, NOT factual truth or prose quality.
"""
import argparse
import hashlib
import json
from pathlib import Path
from knowledge_claims import claim_source_urls, latest_claims

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / 'data/warehouse/typed_knowledge_seed_v3.json'
# Use stable entity/topic pairs, not row order; gaps are deliberately distinct from facts.
CASES = (
 ('C01','Vì sao Hội An còn giữ được cấu trúc phố cổ? Chỉ giải thích dựa vào bằng chứng hiện có.', [('Phố cổ Hội An','topic:09')], [], [('Phố cổ Hội An','topic:27'),('Mỹ Sơn','topic:09')]),
 ('C02','So sánh vai trò lịch sử của Hội An và Mỹ Sơn, không so sánh kiến trúc.', [('Phố cổ Hội An','topic:09'),('Mỹ Sơn','topic:09')], [], [('Phố cổ Hội An','topic:27'),('Mỹ Sơn','topic:27')]),
 ('C03','Bún bò Huế bắt nguồn từ đâu và thường có những thành phần gì? Có biết chính xác năm ra đời không?', [('Bún bò Huế','topic:26/origin'),('Bún bò Huế','topic:26/ingredients')], ['exact_origin_year'], [('Bún bò Huế','topic:26/food_preparation'),('Tỉnh Quảng Trị','topic:26')]),
 ('C04','Nguyễn Du sinh ở đâu, quê gốc ở đâu? Phân biệt hai khái niệm.', [('Nguyễn Du','topic:15')], [], [('Nguyễn Trãi','topic:15'),('Phan Bội Châu','topic:15')]),
 ('C05','Thời điểm thuận lợi theo mùa để đi Lý Sơn và Măng Đen khác nhau thế nào? Có chắc tàu chạy ngày mai không?', [('Quảng Ngãi','topic:03/seasonal_tourism')], ['tomorrow_ferry_status'], [('Hạ Long','topic:03/seasonal_tourism'),('Đà Lạt','topic:03/seasonal_tourism')]),
 ('C06','Hội Gióng ở Sóc Sơn thường diễn ra khi nào theo âm lịch? Cho biết lịch chính thức năm tới.', [('Lễ hội Gióng ở Sóc Sơn','topic:19')], ['next_year_official_schedule'], [('Tỉnh Tuyên Quang','topic:19'),('Tín ngưỡng thờ Mẫu Tam phủ','topic:20')]),
)

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def build():
    raw = SEED.read_bytes()
    rows = latest_claims(json.loads(raw)['records']).values()
    claims = {}
    for r in rows:
        if (r.get('status')!='VERIFIED' or r.get('publication_status')!='APPROVED_FOR_PUBLICATION'
            or r.get('valid_to') or not isinstance(r.get('value'),str)):
            continue
        urls = claim_source_urls(r)
        if not urls: continue
        pair = r['entity'],r['topic_id']
        if pair in claims: raise ValueError('ambiguous scope')
        claims[pair] = {'id':r['knowledge_id'],'entity':r['entity'],'topic':r['topic_id'], 'text':r['value'],'sources':urls}
    required_pairs={pair for _,_,required,_,distractors in CASES for pair in required+distractors}
    if not required_pairs <= set(claims):
        # The clean release intentionally lacks reviewed content. Never
        # fabricate a frozen answer key or silently run a smaller lab.
        raise ValueError('Reviewed lab inventory incomplete; hold comparison')
    packet = {'version':'public-dual-model-lab-v1','seed_sha256':hashlib.sha256(raw).hexdigest(),'cases':[], 'gap_vocabulary':['exact_origin_year','tomorrow_ferry_status','next_year_official_schedule','birthplace','historical_role','ingredient_list']}
    key = {}
    for cid,q,required,gaps,distractors in CASES:
        refs = sorted((claims[p] for p in required+distractors),key=lambda x:x['id'])
        packet['cases'].append({'id':cid,'question':q,'evidence':refs})
        key[cid]={'claim_ids':sorted(claims[p]['id'] for p in required),'gaps':sorted(gaps)}
    packet['packet_sha256']=digest(packet)
    return packet,key

def unique_pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError('duplicate key')
        out[k]=v
    return out

def load_proposal(path):
    raw=Path(path).read_bytes()
    if len(raw)>64000: raise ValueError('proposal too large')
    return json.loads(raw,object_pairs_hook=unique_pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('invalid number')))

def assess(packet,key,proposal):
    if not isinstance(proposal,dict) or set(proposal)!={'packet_sha256','cases'} or proposal['packet_sha256']!=packet['packet_sha256']:
        raise ValueError('wrong packet or schema')
    if not isinstance(proposal['cases'],list) or len(proposal['cases'])!=len(key): raise ValueError('case count')
    seen=set(); output=[]
    for row in proposal['cases']:
        if not isinstance(row,dict) or set(row)!={'id','claim_ids','gaps','answer'}: raise ValueError('case schema')
        cid=row['id']
        if not isinstance(cid,str) or cid not in key or cid in seen: raise ValueError('case identity')
        seen.add(cid)
        case=next(c for c in packet['cases'] if c['id']==cid)
        allowed={e['id'] for e in case['evidence']}
        for f in ('claim_ids','gaps'):
            v=row[f]
            if not isinstance(v,list) or len(v)>16 or not all(isinstance(x,str) and 0<len(x)<=160 for x in v) or len(v)!=len(set(v)):
                raise ValueError('invalid selection')
        if not set(row['claim_ids'])<=allowed: raise ValueError('foreign evidence')
        if not set(row['gaps'])<=set(packet['gap_vocabulary']): raise ValueError('unknown gap code')
        if not isinstance(row['answer'],str) or not 0<len(row['answer'].strip())<=2500: raise ValueError('invalid answer')
        want=key[cid]
        exact=set(row['claim_ids'])==set(want['claim_ids']) and set(row['gaps'])==set(want['gaps'])
        output.append({'id':cid,'selection_matches_key':exact,'missing_claim_ids':sorted(set(want['claim_ids'])-set(row['claim_ids'])),
                       'extra_claim_ids':sorted(set(row['claim_ids'])-set(want['claim_ids'])),
                       'missing_gaps':sorted(set(want['gaps'])-set(row['gaps'])), 'extra_gaps':sorted(set(row['gaps'])-set(want['gaps'])),
                       'answer_review':'MANUAL_REQUIRED'})
    return {'cases':output,'selection_matches':sum(x['selection_matches_key'] for x in output),'total':len(key),'factual_accuracy_score':None,'publication_authorized':False}

def compare(packet,key,first,second=None):
    a=assess(packet,key,first)
    b=assess(packet,key,second) if second is not None else None
    return {'first':a,'second':b,'state':'MANUAL_ANSWER_REVIEW_REQUIRED' if b else 'WAITING_SECOND_MODEL',
            'automatic_publication':False,'external_ai_calls':0,'agreement_is_truth':False}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);ap.add_argument('--first',type=Path);ap.add_argument('--second',type=Path);args=ap.parse_args()
    p,k=build();args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'public-packet.json').write_text(json.dumps(p,ensure_ascii=False,indent=2),encoding='utf8')
    (args.output/'local-key.json').write_text(json.dumps(k,ensure_ascii=False,indent=2),encoding='utf8')
    if args.first:
        r=compare(p,k,load_proposal(args.first),load_proposal(args.second) if args.second else None)
        (args.output/'comparison.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':main()
