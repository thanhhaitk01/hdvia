import unittest
from language_core import response_plan,resolve_followup,compose_overview,review_generated,repetition_flags,review_answer

def s(e='a',name='Điểm A',facet='overview',facts=()):
    return {'entity_id':e,'subject':name,'facet':facet,'label':'Chủ đề','facts':[{'value':v,'event_year':y,'slot':slot} for y,v,slot in facts]}

class Core(unittest.TestCase):
    def test_direct(self): self.assertEqual(response_plan('Huế ở đâu?','GEOGRAPHY')['style'],'DIRECT_FIRST')
    def test_brief(self): self.assertEqual(response_plan('Tóm tắt ngắn gọn lịch sử Huế','HISTORY')['depth'],'BRIEF')
    def test_causal(self): self.assertTrue(response_plan('Vì sao Hội An nổi tiếng?','HISTORY')['needs_reviewed_causal_link'])
    def test_chrono(self): self.assertEqual(response_plan('Các mốc lịch sử Huế','HISTORY')['style'],'CHRONOLOGY')
    def test_script(self): self.assertEqual(response_plan('Thuyết minh Huế','GUIDE_SCRIPT')['style'],'NARRATIVE')
    def test_plan(self): self.assertEqual(response_plan('Đi Huế 3 ngày','ITINERARY')['style'],'ACTION_PLAN')
    def test_follow(self): self.assertEqual(resolve_followup('Còn nơi đó có gì?',{'status':'UNRESOLVED'}, {'session_id':'s','status':'RECOGNIZED','entity_ids':['a']},current_session_id='s')['entity_id'],'a')
    def test_cross_session(self): self.assertIsNone(resolve_followup('Còn nơi đó?',{'status':'UNRESOLVED'},{'session_id':'other','status':'RECOGNIZED','entity_ids':['a']},current_session_id='s'))
    def test_no_ambiguity(self): self.assertIsNone(resolve_followup('Còn nơi đó?',{'status':'AMBIGUOUS'},{'session_id':'s','status':'RECOGNIZED','entity_ids':['a']},current_session_id='s'))
    def test_new_place(self): self.assertIsNone(resolve_followup('Còn nơi đó so với Huế?',{'status':'UNRESOLVED'},{'session_id':'s','status':'RECOGNIZED','entity_ids':['a']},current_session_id='s'))
    def test_no_specific(self): self.assertIsNone(resolve_followup('Còn nơi đó?',{'status':'UNRESOLVED_SPECIFIC'},{'session_id':'s','status':'RECOGNIZED','entity_ids':['a']},current_session_id='s'))
    def test_two_prior(self): self.assertIsNone(resolve_followup('Còn nơi đó?',{'status':'UNRESOLVED'},{'session_id':'s','status':'RECOGNIZED','entity_ids':['a','b']},current_session_id='s'))
    def test_empty(self): self.assertEqual(compose_overview([]),[])
    def test_exact_duplicate(self): self.assertEqual('\n'.join(compose_overview([s(facts=[(None,'Dữ kiện','a'),(None,'Dữ kiện','a')])])).count('Dữ kiện'),1)
    def test_different_scope(self): self.assertEqual('\n'.join(compose_overview([s(facts=[(None,'Dữ kiện','a'),(None,'Dữ kiện','b')]),s(e='b',name='Điểm B',facts=[(None,'Dữ kiện','a')])])).count('Dữ kiện'),3)
    def test_years(self):
        v='\n'.join(compose_overview([s(facet='topic:09',facts=[(2000,'Mốc B','b'),(1900,'Năm 1900 mốc A','a')])]))
        self.assertLess(v.index('1900'),v.index('2000'));self.assertNotIn('1900: Năm 1900',v)
    def test_undated(self): self.assertIn('2000: Mốc B. Mốc chưa rõ.', '\n'.join(compose_overview([s(facet='topic:09',facts=[(2000,'Mốc B','a'),(None,'Mốc chưa rõ','b')])])))
    def test_no_new_claims(self): self.assertNotIn('nhờ','\n'.join(compose_overview([s(facts=[(None,'Mốc A','a'),(None,'Mốc B','b')])])))
    def test_exact_generation(self): self.assertEqual(review_generated([{'id':'a','text':'Năm 2000'}],{'a':'Năm 2000'})['state'],'EXACT_FACTS_ONLY')
    def test_paraphrase_held(self): self.assertEqual(review_generated([{'id':'a','text':'Vào năm 2000'}],{'a':'Năm 2000'})['state'],'HOLD_SEMANTIC_REVIEW')
    def test_number_change_held(self): self.assertEqual(review_generated([{'id':'a','text':'Năm 2001'}],{'a':'Năm 2000'})['state'],'HOLD_SEMANTIC_REVIEW')
    def test_unknown_id(self): self.assertEqual(review_generated([{'id':'b','text':'Năm 2000'}],{'a':'Năm 2000'})['state'],'REJECT_UNKNOWN_OR_DUPLICATE')
    def test_missing(self): self.assertEqual(review_generated([{'id':'a','text':'Năm 2000'}],{'a':'Năm 2000','b':'Năm 2001'})['state'],'REJECT_MISSING_FACT')
    def test_duplicate_id(self): self.assertEqual(review_generated([{'id':'a','text':'Năm 2000'}]*2,{'a':'Năm 2000'})['state'],'REJECT_UNKNOWN_OR_DUPLICATE')
    def test_invalid(self): self.assertEqual(review_generated([{'id':[],'text':'Năm 2000'}],{'a':'Năm 2000'})['state'],'REJECT_INVALID')
    def test_no_publication(self): self.assertFalse(review_generated([{'id':'a','text':'Năm 2000'}],{'a':'Năm 2000'})['publication_authorized'])
    def test_repetition(self): self.assertTrue(repetition_flags('Một câu có đủ nhiều từ để kiểm tra trùng lặp.\nMột câu có đủ nhiều từ để kiểm tra trùng lặp.'))
    def test_distinct(self): self.assertFalse(repetition_flags('Một câu có đủ nhiều từ để kiểm tra trùng lặp.\nHội An là một điểm đến du lịch ở miền Trung.'))
    def test_depth(self): self.assertIn('REVIEW_DEPTH',review_answer({'question':'Vì sao có di sản?','intent':'HISTORY','answer':'Chưa rõ.'})['flags'])
    def test_no_length_penalty(self): self.assertNotIn('REVIEW_DEPTH',review_answer({'question':'Ở đâu?','intent':'GEOGRAPHY','answer':'Huế.'})['flags'])
    def test_existing_cross_facet_contract(self):
        value='Dữ kiện mẫu năm 1999.'
        result='\n'.join(compose_overview([s(facts=[(1999,value,None)]),s(facet='topic:09',facts=[(1999,value,None)])]))
        self.assertEqual(result.count(value),1)
        self.assertIn('1999: '+value,result)
    def test_route_format(self): self.assertEqual(response_plan('Đi Huế bao xa?','ROUTE')['style'],'ACTIONABLE_FACTS')
    def test_topic_overview(self): self.assertEqual(response_plan('Những giá trị văn hóa?','CULTURE')['style'],'TOPIC_OVERVIEW')
    def test_near_overlap(self): self.assertTrue(repetition_flags('Không gian văn hóa đô thị biển miền Trung giao thoa với Quảng Nam; ẩm thực nổi bật.\nKhông gian đô thị biển miền Trung, giao thoa văn hóa Đà Nẵng – Quảng Nam.'))
