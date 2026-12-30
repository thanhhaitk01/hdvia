import unittest
from copy import deepcopy
from xml.etree.ElementTree import fromstring
from guide_voice_editor import (scene_pair,refine_scene,voice_plan,prepare_review_pairs,learn_review_preferences)
from test_guide_narrative_scene import NAME,ARTIFACT,STRUCTURE,HOUSE,TRADE
from test_phase2_narration import answer,claim,subject
from guide_structure import guide_delivery_review

class VoiceEditorTests(unittest.TestCase):
    def test_safe_scene(self):
        pair=scene_pair(NAME,'topic:16','GENERAL')
        base=(pair['operation'],pair['QUESTION'])
        variant=refine_scene(NAME,'topic:16','GENERAL',base,['Câu hỏi?'],longform=True,output_format='SPOKEN')
        self.assertEqual(variant,(pair['operation'],pair['DECLARATIVE']))
        self.assertIn('1719',variant[1])
        self.assertIsNone(refine_scene(NAME,'topic:16','GENERAL',base,['Câu kể.'],longform=True,output_format='SPOKEN'))
        self.assertIsNone(refine_scene(NAME,'topic:16','GENERAL',base,['Câu hỏi?'],longform=False,output_format='SPOKEN'))
        self.assertIsNone(scene_pair(HOUSE,'topic:27','GENERAL'))
    def test_voice_exact_round_trip(self):
        paragraphs=[' '.join(['Một câu chuyện lịch sử về phố cổ Hội An và những mái nhà xưa']*2)+', '+ ' '.join(['gợi lại dấu ấn văn hóa và giao thương giữa nhiều cộng đồng']*2)+'.','Năm 1719, số liệu 12,5 và ký hiệu <mẫu> & tiếng Việt.']
        plan=voice_plan(paragraphs,include_segments=True)
        actual=[ ''.join(p.itertext()) for segment in plan['segments'] for p in fromstring(segment)]
        self.assertEqual(paragraphs,actual)
        self.assertLess(plan['selected']['long_groups'],plan['baseline']['long_groups'])
        self.assertFalse(plan['audio_generated'])
        self.assertFalse(plan['playback_authorized'])
        self.assertRaises(ValueError,voice_plan,['mẫu '*121],include_segments=True)
        self.assertRaises(ValueError,voice_plan,['invalid\x00'],include_segments=True)
    def test_runtime_and_tamper(self):
        p=subject('voice','Bến Mẫu')
        rows=[claim(p,key,facet,raw,claim_slot=key) for key,facet,raw in [('a_name','topic:16',NAME),('b_artifact','topic:16',ARTIFACT),('a_structure','topic:27',STRUCTURE),('b_space','topic:27',HOUSE),('trade','topic:09',TRADE)]]
        q='Soạn lời thuyết minh sinh động tại điểm 30 phút về lịch sử, di sản và kiến trúc Bến Mẫu'
        r,rep=answer(q,[p],rows,via_conversation=True)
        self.assertGreaterEqual(rep['voice_editorial_review']['refined_claim_count'],1)
        self.assertFalse(any('MISMATCH' in g for g in guide_delivery_review(q,['script'],r)['gaps']))
        altered=deepcopy(r)
        altered['cognition']['guide_quality']['voice_editorial_review']['segment_count']+=1
        self.assertIn('VOICE_EDITORIAL_TRACE_MISMATCH',guide_delivery_review(q,['script'],altered)['gaps'])
        altered=deepcopy(r)
        trace=next(t for t in altered['cognition']['guide_quality']['rendered_claims'] if t.get('voice_editorial_variant'))
        trace['voice_editorial_variant']='FORGED'
        self.assertIn('SYNTHESIS_RECONSTRUCTION_MISMATCH',guide_delivery_review(q,['script'],altered)['gaps'])
    def test_feedback_requires_current_evidence_independent_support(self):
        p=subject('review','Bến Mẫu')
        rows=[claim(p,str(i),'topic:16',NAME) for i in range(5)]
        pairs=prepare_review_pairs(rows)
        self.assertEqual(len(pairs),5)
        votes=[{'pair_id':pid,'reviewer_id':f'reviewer_{i}','preferred':'DECLARATIVE'} for pid in pairs for i in range(3)]
        report=learn_review_preferences(pairs,votes)
        self.assertEqual(report['results'][0]['state'],'OWNER_REVIEW_REQUIRED')
        self.assertEqual(report['results'][0]['suggested_variant'],'DECLARATIVE')
        self.assertFalse(report['production_policy_changed'])
        self.assertEqual(learn_review_preferences(pairs,votes+votes)['results'][0]['votes'],15)
        conflict={**votes[0],'preferred':'QUESTION'}
        self.assertEqual(learn_review_preferences(pairs,votes+[conflict])['results'][0]['votes'],14)
        self.assertEqual(learn_review_preferences(pairs,votes+[dict(votes[0],preferred=[])])['results'][0]['votes'],15)
        self.assertIsNone(learn_review_preferences(pairs,votes[::3])['results'][0]['suggested_variant'])
        rows[0]['status']='REVOKED'
        self.assertIsNone(learn_review_preferences(prepare_review_pairs(rows),votes)['results'][0]['suggested_variant'])

if __name__=='__main__': unittest.main()
