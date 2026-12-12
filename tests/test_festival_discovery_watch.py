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

if __name__=="__main__":
    unittest.main()
