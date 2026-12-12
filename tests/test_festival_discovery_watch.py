import unittest
from datetime import date
from pathlib import Path
from festival_discovery_watch import plan_watch

class FestivalDiscoveryWatchTests(unittest.TestCase):
    def test_rotate_all_units_and_years_without_known_event(self):
        root=Path(__file__).resolve().parents[1]
        state={}
        for _ in range(6):
            state=plan_watch(root,state,today=date(2026,12,12),cap=12)
        self.assertEqual(state["coverage_units"],34)
        self.assertEqual(len(state["pending"]),68)
        self.assertEqual({r["edition_year"] for r in state["pending"]},{2026,2027})
        self.assertEqual(len({r["task_id"] for r in state["pending"]}),68)
        self.assertTrue(all(not r["publication_authorized"] and not r["live_search_executed"] for r in state["pending"]))
    def test_year_rollover_resets_scope_without_promoting_old_tasks(self):
        root=Path(__file__).resolve().parents[1]
        old=plan_watch(root,today=date(2026,12,12))
        new=plan_watch(root,old,today=date(2027,1,1))
        self.assertEqual(new["scope_years"],[2027])
        self.assertTrue(all(r["edition_year"]==2027 for r in new["pending"]))

    def test_retained_watch_cannot_inherit_execution_or_wrong_identity(self):
        root=Path(__file__).resolve().parents[1]
        today=date(2026,12,12)
        old=plan_watch(root,today=today,cap=2)
        first,second=old["pending"]
        first.update(publication_authorized=True,live_search_executed=True,
                     source_read_authorized=True,execution_authorized=True)
        second["province_name"]="Wrong fixture"
        new=plan_watch(root,old,today=today,cap=2)
        retained={r["task_id"]:r for r in new["pending"]}
        self.assertIn(first["task_id"],retained)
        self.assertNotIn(second["task_id"],retained)
        self.assertTrue(all(not r["publication_authorized"] and not r["live_search_executed"]
                            and not r["source_read_authorized"] and not r["execution_authorized"]
                            for r in retained.values()))

if __name__=="__main__":
    unittest.main()
