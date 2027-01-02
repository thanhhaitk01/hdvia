"""On-demand support: no live provider calls, no rights escalation."""
import unittest
import json
from unittest.mock import patch
from agent import AgentPermissionError
from support_agents import ROLES, tool, review, operational_need
import operational_cycle
import io
from contextlib import redirect_stdout

SHA = "a"*40

def ticket(number, count=1):
    _, reason, metric, _ = ROLES[number]
    return {"release": SHA, "scope": "DEVELOPMENT", "reason": reason,
            "metrics": {metric: count}}

def execute(number, request=None, **kwargs):
    defaults = dict(allowed={tool(number)}, current_release=SHA, verified=True, stop=False)
    defaults.update(kwargs)
    return review(number, ticket(number) if request is None else request, **defaults)

class Support(unittest.TestCase):
    def test_ten_roles_are_independent_and_advisory(self):
        for n in range(1, 11):
            with self.subTest(role=n):
                r=execute(n)
                self.assertEqual(r["agent"],n)
                self.assertEqual(r["status"],"HOLD_REVIEW_REQUIRED")
                self.assertEqual(r["provider_calls"],0)
                self.assertEqual(r["database_writes"],0)
                for f in ("model_called","execution_authorized","publication_authorized","release_authorized"):
                    self.assertIs(r[f],False)
                self.assertEqual(r, execute(n))
    def test_permissions_and_gates(self):
        for bad in (dict(allowed=set()),dict(verified=False),dict(stop=True)):
            with self.assertRaises(AgentPermissionError): execute(1,**bad)
        with self.assertRaises(ValueError): execute(1,current_release="b"*40)
        for role in (0,11,True,"1"):
            with self.assertRaises(ValueError): tool(role)
    def test_invalid_inputs(self):
        for count in (0,-1,True,1.5,1000001,"secret"):
            with self.assertRaises(ValueError): execute(1,ticket(1,count))
        for bad in (dict(ticket(1),scope="ACCEPTANCE"),dict(ticket(1),reason="OTHER"),
                    dict(ticket(1),user="private"),ticket(2)):
            with self.assertRaises(ValueError): execute(1,bad)
    def test_need_only(self):
        processes={"21":{"status":"HOLD_QUALITY_GATE_OR_NEW_EVIDENCE"},
                   "24":{"current_scope":True},
                   "27":{"regressed":0,"by_route":{"CHECK_BASE_COMPLETENESS":64,"CHECK_BASE_RETRIEVAL":4}}}
        self.assertEqual(operational_need(SHA,"campaign",processes)["agent"],6)
        processes["27"]["regressed"]=1
        self.assertEqual(operational_need(SHA,"campaign",processes)["agent"],4)
        processes["24"]["current_scope"]=False
        self.assertIsNone(operational_need(SHA,"campaign",processes))
        processes["24"]["current_scope"]=True
        processes["21"]["status"]="WATCHDOG_WAIT"
        self.assertIsNone(operational_need(SHA,"campaign",processes))
        self.assertIsNone(operational_need(SHA,"unknown",{}))
    def test_weather_only_on_verified_need(self):
        p={"09":{"status":"HOLD_MISSING_IMPACT"},"26":{"status":"CHECKED_AUTHENTICATED_REFRESH"}}
        self.assertEqual(operational_need(SHA,"weather-watch",p)["agent"],8)
        p["26"]["status"]="HOLD_RECONCILE"
        self.assertIsNone(operational_need(SHA,"weather-watch",p))
    def test_existing_emit_advisory_no_job_or_action(self):
        p={"21":{"status":"HOLD_QUALITY_GATE_OR_NEW_EVIDENCE"},
           "24":{"current_scope":True},"27":{"regressed":0,"by_route":{"CHECK_BASE_RETRIEVAL":4}}}
        out=io.StringIO()
        with redirect_stdout(out): operational_cycle.emit(SHA,1,"campaign",p)
        receipt=json.loads(out.getvalue().split(" ",1)[1])
        self.assertEqual(receipt["processes"],p)
        self.assertEqual(receipt["support_advisory"]["agent"],2)
        self.assertFalse(receipt["publication_authorized"])
        out=io.StringIO()
        with redirect_stdout(out): operational_cycle.emit(SHA,2,"campaign",{})
        self.assertNotIn("support_advisory",out.getvalue())

    def test_advisory_exception_does_not_break_native_receipt(self):
        out=io.StringIO()
        with patch("support_agents.operational_need",side_effect=RuntimeError), redirect_stdout(out):
            operational_cycle.emit(SHA,3,"campaign",{})
        receipt=json.loads(out.getvalue().split(" ",1)[1])
        self.assertEqual(receipt["support_advisory_status"],"HOLD_SUPPORT_UNAVAILABLE")
        self.assertEqual(receipt["processes"],{})
