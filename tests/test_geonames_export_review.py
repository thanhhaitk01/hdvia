import io
import unittest
import zipfile
from datetime import date
from qa.geonames_export_review import parse, subjects
from selfqa_feedback_loop import offline

def row(gid,name,kind="P",code="PPL",country="VN",stamp="2026-12-10"):
    return "\t".join([gid,name,name,"","10.0","106.0",kind,code,country,"","00","","","","0","","0","Asia/Ho_Chi_Minh",stamp])

def archive(lines,filename="VN.txt"):
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr(filename,"\n".join(lines)+"\n")
    return out.getvalue()

class GeoNamesExportTests(unittest.TestCase):
    def test_exact_names_ambiguities_and_no_sensitive_metadata(self):
        wanted=[{"scope_id":"adm:qa","name":"Huế","names":["Huế"],"scope_kind":"ADMIN_REFERENCE_ONLY"},
                {"scope_id":"dst:qa","name":"Nơi khác","names":["Nơi khác"],"scope_kind":"DESTINATION_REFERENCE_ONLY"}]
        data=archive([row("1","Huế"),row("2","Huế","A","ADM1"),
                      row("3","Huế","S","MILB"),row("4","Hue"),row("5","Huế",country="XX")])
        with offline():
            result=parse(data,wanted,today=date(2026,12,14))
        self.assertEqual(result["rows_scanned"],5)
        self.assertEqual(result["rows"][0]["state"],"HOLD_MULTIPLE_NAME_MATCHES")
        self.assertEqual(result["rows"][0]["match_count"],2)
        self.assertEqual(result["rows"][1]["state"],"HOLD_SOURCE_DISCOVERY")
        self.assertFalse(result["publication_authorized"])
        for item in result["rows"][0]["candidates"]:
            self.assertFalse(item["identity_verified"])
            self.assertNotIn("latitude",item)
            self.assertNotIn("longitude",item)
    def test_invalid_or_duplicate_input_fails(self):
        wanted=[{"scope_id":"qa","name":"Huế","names":["Huế"],"scope_kind":"ADMIN_REFERENCE_ONLY"}]
        for bad in (archive([row("1","Huế"),row("1","Huế")]),
                    archive([row("1","Huế")],"../VN.txt"),
                    archive(["bad"]),
                    archive([row("1","Huế",stamp="2099-01-01")])):
            with self.assertRaises(ValueError):
                parse(bad,wanted,today=date(2026,12,14))
    def test_real_catalog_scope(self):
        with offline():
            rows=subjects()
        self.assertEqual(sum(r["scope_kind"]=="ADMIN_REFERENCE_ONLY" for r in rows),34)
        self.assertEqual(len(rows),len({r["scope_id"] for r in rows}))

if __name__=="__main__":
    unittest.main()
