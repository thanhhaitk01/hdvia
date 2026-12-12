import unittest
from qa.persona_reference_handoff import build_reference_tasks

class PersonaReferenceHandoffTests(unittest.TestCase):
    def test_specific_link_is_task_not_evidence(self):
        url="https://whc.unesco.org/en/list/678"
        row={"status":"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","entity_id":"adm:46",
             "domain":"HISTORY","case_id":"fixture","task_id":"r:fixture","question":"Lịch sử Huế",
             "read":{"revision":2,"authority_reference_urls":[url,"https://dsvh.gov.vn/fixture","https://evil.example/fixture"]},
             "structured_reference":{"revision":4,"authority_reference_urls":[url]}}
        tasks=build_reference_tasks(row)
        self.assertEqual(len(tasks),2)
        self.assertEqual(tasks[0]["source_url"],url)
        self.assertEqual(len(tasks[0]["origins"]),2)
        self.assertEqual(tasks[0]["status"],"HOLD_SOURCE_ACCESS_REVIEW")
        self.assertFalse(tasks[0]["automatic_collection"])
        self.assertFalse(tasks[0]["claim_verified"])
        self.assertEqual(tasks,build_reference_tasks(row))
        self.assertNotEqual(tasks[0]["review_task_id"],build_reference_tasks(dict(row,entity_id="adm:44"))[0]["review_task_id"])
    def test_census_not_evidence_for_tourism_suggestions(self):
        row={"status":"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","entity_id":"adm:68",
             "domain":"TOURISM","case_id":"fixture","question":"Điểm tham quan ít đi bộ?",
             "read":{"revision":2,"authority_reference_urls":["https://www.nso.gov.vn/wp-content/uploads/2019/12/Ket-qua-toan-bo-Tong-dieu-tra-dan-so-va-nha-o-2019.pdf"]}}
        self.assertEqual(build_reference_tasks(row),[])
        row["domain"]="GEOGRAPHY"
        self.assertEqual(len(build_reference_tasks(row)),1)
        self.assertFalse(build_reference_tasks(row)[0]["claim_verified"])
    def test_unresolved_scope_never_dispatched(self):
        self.assertEqual(build_reference_tasks({"status":"HOLD_SCOPE_OR_REVISION_UNRESOLVED"}),[])
    def test_malformed_revision_and_links_fail_closed(self):
        row={"status":"HOLD_TOPIC_SECTION_MISSING","entity_id":"adm:46","domain":"HISTORY","case_id":"fixture","question":"Lịch sử Huế",
             "read":{"revision":True,"authority_reference_urls":["https://dsvh.gov.vn/fixture"]}}
        self.assertEqual(build_reference_tasks(row),[])
        row["read"]["revision"]=2
        row["read"]["authority_reference_urls"]=["https://dsvh.gov.vn/","https://dsvh.gov.vn/x?secret=1","https://dsvh.gov.vn.evil.example/x"]
        self.assertEqual(build_reference_tasks(row),[])

if __name__=="__main__":
    unittest.main()
