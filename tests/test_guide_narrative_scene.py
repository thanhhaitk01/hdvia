"""Offline, source-bound narrative scenes and exact historical object links."""
from copy import deepcopy
from hashlib import sha256
import unittest
from guide_discourse import render_vivid_clause
from guide_narrative_scene import historical_object_bridge
from guide_structure import guide_delivery_review
from test_phase2_narration import answer, claim, subject

NAME="Chúa Nguyễn Mẫu đặt tên Cầu Bạn cho Chùa Mẫu khi đến Bến Mẫu năm 1719. Công trình khảo cứu của cơ quan mẫu giải thích tên ấy theo ý nghĩa cây cầu dành cho những người bạn từ nơi xa đến."
STRUCTURE="Nghiên cứu nghệ thuật trang trí Chùa Mẫu phân biệt hai bộ phận chính của công trình là nhịp cầu và nơi thờ tự, được xây liền với nhau. Sự kết hợp đó tạo nên nét riêng của kiến trúc di tích."
ARTIFACT="Bảo tàng Mẫu tại số 12 Phố Mẫu được thành lập năm 1995 với sự hỗ trợ của chuyên gia. Những đồ gốm tìm thấy ở các địa điểm khảo cổ Bến Mẫu giúp tìm hiểu mạng lưới buôn bán đường biển trong quá khứ."
HOUSE="Một nghiên cứu về nhà cổ Bến Mẫu mô tả cách tổ chức không gian theo chiều dọc của kiểu nhà truyền thống: phía trước phục vụ việc bán hàng, kế đó là khoảng sân và nhà nối, tiếp đến phần ở của gia đình, cuối nhà bố trí nơi nấu nướng và vệ sinh."
TRADE="Từ cuối thế kỷ XVI đến thế kỷ XVIII, Bến Mẫu còn tiếp nhận hàng sứ của Vùng Mẫu vào thị trường Vùng Khác, theo công trình nghiên cứu về giao thương."

def check_scene_source_scope_and_format():
    for raw,facet,op in [(NAME,'topic:16','VIVID_HISTORICAL_NAME_STORY'),(STRUCTURE,'topic:27','VIVID_TANGIBLE_HERITAGE_STORY'),(ARTIFACT,'topic:16','VIVID_ARTIFACT_HISTORY_STORY'),(HOUSE,'topic:27','VIVID_LIVED_SPACE_STORY'),(TRADE,'topic:09','VIVID_HISTORICAL_EXCHANGE')]:
        for format in ('SPOKEN','ARTICLE'):
            result=render_vivid_clause(raw,facet,None,output_format=format)
            assert result and result[0]==op,(raw,result)
            if format=='ARTICLE': assert '?' not in result[1]
            assert render_vivid_clause(raw,'topic:24',None) is None
            assert render_vivid_clause(raw,facet,1900) is None
        assert render_vivid_clause(raw.replace('năm 1719','năm 1719 hoặc 1720') if raw==NAME else 'Tương truyền '+raw,facet,None) is None

def check_runtime_exact_historical_thread_and_tamper():
    p=subject('scene','Bến Mẫu'); rows=[claim(p,'trade','topic:09',TRADE),claim(p,'name','topic:16',NAME,claim_slot='name'),claim(p,'artifact','topic:16',ARTIFACT,claim_slot='artifact'),claim(p,'structure','topic:27',STRUCTURE,claim_slot='structure'),claim(p,'space','topic:27',HOUSE,claim_slot='space')]
    q='Soạn lời thuyết minh sinh động tại điểm 5 phút về lịch sử, di sản và kiến trúc Bến Mẫu'
    r,report=answer(q,[p],rows,via_conversation=True)
    assert report['fact_count']==5
    assert report['discourse_profile']['explicit_reconstructions']==5
    idx=next(t['answer_line_index'] for t in report['rendered_claims'] if t.get('historical_object_bridge'))
    assert 'Trở lại với câu chuyện về Chùa Mẫu' in r['answer']
    assert 'Năm 1719' in r['answer'] and 'buôn bán đường biển trong quá khứ' in r['answer']
    assert not any('MISMATCH' in g for g in guide_delivery_review(q,['script'],r)['gaps'])
    for change in ('wrong_anchor','missing_metadata','wrong_source'):
        altered=deepcopy(r);rep=altered['cognition']['guide_quality'];trace=next(t for t in rep['rendered_claims'] if t.get('historical_object_bridge'));lines=altered['answer'].splitlines()
        if change=='wrong_anchor':
            lines[idx]=lines[idx].replace('Trở lại với câu chuyện về Chùa Mẫu','Trở lại với câu chuyện về Chùa Khác');trace['historical_object_bridge']['text']=trace['historical_object_bridge']['text'].replace('Chùa Mẫu','Chùa Khác');trace['paragraph_sha256']=sha256(lines[idx].encode()).hexdigest()
        elif change=='missing_metadata': trace.pop('historical_object_bridge')
        else: trace['historical_object_bridge']['from']='0'*64
        altered['answer']='\n'.join(lines)
        assert 'SYNTHESIS_RECONSTRUCTION_MISMATCH' in guide_delivery_review(q,['script'],altered)['gaps'],change

def check_reject_wrong_object_entity_and_unreviewed_dates():
    a={'entity_id':'sample','facet':'topic:16','claim_ids':['a']};b={'entity_id':'sample','facet':'topic:27','claim_ids':['b']}
    def link(early=NAME,current=STRUCTURE,first=a,second=b):
        return historical_object_bridge(early,current,earlier_trace=first,current_trace=second,output_format='SPOKEN')
    assert link()
    assert link(current=STRUCTURE.replace('Chùa Mẫu','Chùa Khác')) is None
    assert link(second={**b,'entity_id':'different'}) is None
    assert link(second={**b,'event_year':1900}) is None
    assert link(first={**a,'valid_from':'2020-01-01'}) is None
    assert link(second={**b,'claim_ids':['a']}) is None


class NarrativeSceneTests(unittest.TestCase):
    def test_scope(self): check_scene_source_scope_and_format()
    def test_runtime(self): check_runtime_exact_historical_thread_and_tamper()
    def test_reject(self): check_reject_wrong_object_entity_and_unreviewed_dates()
