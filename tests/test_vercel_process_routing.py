import unittest
from unittest.mock import MagicMock
from vercel_process_routing import routing_report,read_receipts
from hdvia_evolution_control import PROCESS_IDS

class VercelProcessRoutingTests(unittest.TestCase):
    def test_exact_28_not_claimed_running(self):
        r=routing_report({},{"state":"NO_TICK_RECEIPT","latest":None})
        self.assertEqual([x["id"] for x in r["processes"]],list(PROCESS_IDS))
        self.assertEqual(sum(r["routes"].values()),28)
        self.assertFalse(r["all_processes_running"])
        self.assertTrue(all(x["acceptance"]=="NOT_VERIFIED" for x in r["processes"]))
        self.assertEqual(r["routes"]["HOLD_SHARED_LEDGER"],7)
    def test_receipt_does_not_promote_other_lanes(self):
        env={"VERCEL_ENV":"production","HDVIA_NATIVE_CRON_ENABLED":"1","CRON_SECRET":"x"*32}
        r=routing_report(env,{"state":"RECEIPT_PRESENT","latest":{"slot":10,"status":"WEATHER_COMPLETED","weather_count":1}})
        self.assertTrue(r["native_enabled"])
        rows={x["id"]:x for x in r["processes"]}
        self.assertEqual(rows["09"]["runtime_state"],"PARTIAL_TICK_RECEIPT_REVIEW")
        self.assertEqual(rows["02"]["runtime_state"],"HOLD_SHARED_LEDGER_AND_WORKER")
        self.assertEqual(rows["27"]["runtime_state"],"PLAN_ONLY")
        self.assertFalse(r["all_processes_running"])
    def test_sqlite_is_not_durable_receipt(self):
        c=MagicMock(backend="sqlite")
        self.assertEqual(read_receipts(lambda:c)["state"],"HOLD_PERSISTENT_POSTGRES")
        c.execute.assert_not_called()
        c.close.assert_called_once()
    def test_missing_table_is_hold(self):
        c=MagicMock(backend="postgres")
        c.execute.return_value.fetchone.return_value={"present":False}
        self.assertEqual(read_receipts(lambda:c)["state"],"HOLD_TICK_MIGRATION")
        c.close.assert_called_once()
