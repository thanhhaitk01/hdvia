import unittest
from datetime import datetime, timezone, timedelta
from copy import deepcopy
from api_adapters import OpenAPIAdapter
from source_registry import public_reference_leads, allowed_for_auto

class OfficialSourcePreviewTests(unittest.TestCase):
    def test_map_sources_are_reference_only_and_routed(self):
        expected={"GEOGRAPHY":{"vietnam_spatial_data_portal","vietnam_admin_boundary_portal","vietnam_basemap_portal"},
                  "SAFETY":{"vietnam_disaster_monitoring","vietnam_landslide_flood_warning"},
                  "CULTURE":{"vietnam_cultural_atlas"},"WEATHER":{"met_norway_locationforecast"}}
        for domain,ids in expected.items():
            rows={r["source_id"]:r for r in public_reference_leads(domain)}
            self.assertTrue(ids<=set(rows))
            for sid in ids:
                self.assertFalse(allowed_for_auto(sid))
                self.assertFalse(rows[sid]["automatic_collection"])
                self.assertFalse(rows[sid]["verified"])

    def test_met_preview_no_invented_fields_or_live_authority(self):
        now=datetime(2026,12,13,15,tzinfo=timezone.utc)
        series=[]
        for i in range(30):
            t=now+timedelta(hours=6*i)
            series.append({"time":t.isoformat(),"data":{"instant":{"details":{
                "air_temperature":25+i%2,"wind_speed":3}}}})
        payload={"type":"Feature","geometry":{"type":"Point","coordinates":[108.2,16.05,0]},
                 "properties":{"meta":{"updated_at":now.isoformat(),"units":{"air_temperature":"celsius","wind_speed":"m/s"}},
                  "timeseries":series}}
        result=OpenAPIAdapter.met_norway_preview(payload,16.05,108.2,now=now)
        self.assertEqual(result["status"],"OFFLINE_CANDIDATE")
        self.assertEqual(len(result["days"]),7)
        self.assertFalse(result["live"])
        self.assertFalse(result["publication_authorized"])
        self.assertEqual(result["external_calls"],0)
        self.assertEqual(result["days"][0]["sampled_wind_max_kmh"],10.8)
        self.assertIsNone(result["days"][0]["precipitation_probability_pct"])
        self.assertFalse(result["days"][0]["full_day_extrema_verified"])
        self.assertEqual(OpenAPIAdapter.met_norway_preview(payload,16.2,108.2,now=now)["status"],"INVALID_PREVIEW")
        self.assertEqual(OpenAPIAdapter.met_norway_preview(payload,16.05,108.2,now=now+timedelta(hours=13))["status"],"STALE_PREVIEW")
        wrong=deepcopy(payload)
        wrong["properties"]["meta"]["units"]["wind_speed"]="km/h"
        self.assertEqual(OpenAPIAdapter.met_norway_preview(wrong,16.05,108.2,now=now)["status"],"INVALID_PREVIEW")

if __name__=="__main__":
    unittest.main()
