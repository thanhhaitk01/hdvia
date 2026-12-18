import unittest
from answer_focus import question_focus, review_focus_collisions
class FocusTest(unittest.TestCase):
    def test_intents(self):
        for q,intent,want in [('Chi tiết kiến trúc nào dễ bị hiểu sai?','ARCHITECTURE','MISCONCEPTION'),('Kiến trúc nổi bật?','ARCHITECTURE','OVERVIEW'),('Nguồn gốc và cách thưởng thức món ăn?','FOOD','ORIGIN_TASTING'),('Các mốc hình thành Huế','HISTORY','CHRONOLOGY'),('Nhân vật hoặc sự kiện lịch sử nào?','HISTORY','PEOPLE_EVENTS'),('Nên tham quan vào thời điểm nào?','TOURISM','SEASON'),('Tuyến thay thế nào khi ùn tắc?','ROUTE','ALTERNATIVE'),('Bao xa và bao lâu?','ROUTE','DISTANCE_TIME'),('HDV nên giải thích gì?','CULTURE','GUIDE_EXPLANATION'),('Ảnh nào gắn sai?','MEDIA','MISIDENTIFICATION')]:
            with self.subTest(q=q): self.assertEqual(question_focus(q,intent)['focus'],want)
    def row(self,q,entity='a',answer='Câu trả lời.',intent='ARCHITECTURE'):
        return {'question':q,'intent':intent,'subjects':[{'entity_id':entity}],'answer':answer}
    def test_collision(self):
        r=review_focus_collisions([self.row('Kiến trúc nổi bật?'),self.row('Chi tiết nào dễ bị hiểu sai?')]); self.assertEqual(len(r['collision_groups']),1); self.assertFalse(r['publication_authorized']); self.assertEqual(r['score_delta'],0)
    def test_equivalent(self): self.assertFalse(review_focus_collisions([self.row('Kiến trúc nổi bật?'),self.row('Đặc điểm kiến trúc?')])['collision_groups'])
    def test_separate_entity(self): self.assertFalse(review_focus_collisions([self.row('Kiến trúc nổi bật?'),self.row('Chi tiết nào dễ bị hiểu sai?',entity='b')])['collision_groups'])
    def test_different_answers(self): self.assertFalse(review_focus_collisions([self.row('Kiến trúc nổi bật?'),self.row('Chi tiết nào dễ bị hiểu sai?',answer='Khác.')])['collision_groups'])
    def test_unidentified(self):
        row=self.row('Chi tiết nào dễ bị hiểu sai?');row['subjects']=[];self.assertFalse(review_focus_collisions([self.row('Kiến trúc nổi bật?'),row])['collision_groups'])
    def test_blank(self): self.assertFalse(review_focus_collisions([self.row('Kiến trúc nổi bật?',answer=''),self.row('Chi tiết nào dễ bị hiểu sai?',answer='')])['collision_groups'])
    def test_no_overclaim(self): self.assertEqual(question_focus('Mốc lịch sử','FOOD')['focus'],'OVERVIEW')
if __name__=='__main__': unittest.main()
