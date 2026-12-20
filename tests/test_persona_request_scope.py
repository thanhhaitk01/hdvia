import unittest
from conversation_engine import ConversationIntelligenceEngine
from guide_request_policy import explicit_intro_script
from knowledge_recognition import recognize

class PersonaRequestScopeTests(unittest.TestCase):
    def test_coach_introduction_not_transport(self):
        engine=ConversationIntelligenceEngine()
        q="Mai tôi dẫn đoàn đến Thành phố Đà Nẵng. Viết giúp tôi đoạn giới thiệu 3 phút trên xe về địa phương này."
        self.assertTrue(explicit_intro_script(q))
        self.assertEqual(engine._primary_intent(q,["TRANSPORT","GUIDE_SCRIPT","DESTINATION"]),"GUIDE_SCRIPT")
        self.assertFalse(explicit_intro_script("Giới thiệu xe đưa đón sân bay"))
    def test_family_not_unknown_communal_house(self):
        q="Gia đình mình có hai ngày ở Tỉnh Quảng Trị, nên chọn những trải nghiệm nào?"
        result=recognize(q)
        self.assertNotIn("đình",result["unresolved_specific"])
        self.assertTrue(any(e["entity_id"]=="adm:44" for e in result["entities"]))
        self.assertIn("đình",recognize("Đình Zzqa chưa biết ở Tỉnh Quảng Trị")["unresolved_specific"])
    def test_craft_category_not_unknown_village(self):
        self.assertNotIn("làng",recognize("Làng nghề ở Tỉnh Quảng Trị có gì?")["unresolved_specific"])
if __name__=="__main__":
    unittest.main()
