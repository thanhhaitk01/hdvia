import unittest
from journey_operations import events, transfer_segments, valid_leg_geometry
from journey_workspace_view import workspace_view

GEOM = {"type":"LineString","coordinates":[[107.59,16.46],[108.2,16.05]]}
PLACES = [{"name":"Huế","lat":16.46,"lon":107.59},{"name":"Đà Nẵng","lat":16.05,"lon":108.2}]


def provider(_coords):
    return {"ok":True,"provider":"osrm","freshness":{"state":"CACHE"},
            "data":{"routes":[{"distance":97000,"duration":7200,"geometry":GEOM}]}}


class TourRouteGeometryTests(unittest.TestCase):
    def test_geometry_is_carried_only_for_road(self):
        legs = transfer_segments(events("08:00: Xe Huế – Đà Nẵng.\n09:00: Tàu biển Huế – Đà Nẵng."), PLACES, provider)
        self.assertEqual(legs[0]["route_geometry"], GEOM)
        self.assertEqual(legs[0]["route_geometry_status"], "OSRM_CACHE_GEOMETRY")
        self.assertNotIn("route_geometry", legs[1])
        result = {"operations":{"kind":"SUPPLIED_TOUR","days":[{"day":1,"transfer_segments":legs}]}}
        projected = workspace_view(result)
        self.assertEqual(len(projected["road_segments"]),1)
        self.assertEqual(projected["road_segments"][0]["route_geometry"], GEOM)
        self.assertNotIn("source_text", projected["road_segments"][0])
        result["pending_clarification"] = [{"mention":"Tên trùng"}]
        self.assertEqual(workspace_view(result)["road_segments"], [])

    def test_bad_geometry_and_optional_legs(self):
        for coords in ([], [[107,16],[107,16]], [[107,16],[108,float("nan")]],
                       [[107,16],[190,16]], [[True,16],[108,16]]):
            self.assertIsNone(valid_leg_geometry({"type":"LineString","coordinates":coords}))
        legs = transfer_segments(events("08:00: Xe hoặc tàu biển Huế – Đà Nẵng."), PLACES, provider)
        self.assertTrue(all("route_geometry" not in l for l in legs))

    def test_no_invented_geometry(self):
        def missing(coords):
            r = provider(coords)
            r["data"]["routes"][0].pop("geometry")
            return r
        legs = transfer_segments(events("08:00: Xe Huế – Đà Nẵng."), PLACES, missing)
        self.assertEqual(legs[0]["distance_km"],97)
        self.assertNotIn("route_geometry",legs[0])

    def test_other_leg_geometry_never_reaches_tour_brief_or_map(self):
        def reversed_provider(coords):
            r = provider(coords)
            r["data"]["routes"][0]["geometry"] = {
                "type": "LineString",
                "coordinates": list(reversed(GEOM["coordinates"])),
            }
            return r
        legs = transfer_segments(events("08:00: Xe Huế – Đà Nẵng."), PLACES, reversed_provider)
        self.assertNotIn("route_geometry", legs[0])
        self.assertIsNone(legs[0]["distance_km"])
        result = {"operations":{"kind":"SUPPLIED_TOUR","days":[{"day":1,"transfer_segments":legs}]}}
        self.assertEqual(workspace_view(result)["road_segments"], [])

    def test_invalid_supplied_geometry_cannot_supply_tour_metrics(self):
        def invalid_provider(coords):
            r = provider(coords)
            r["data"]["routes"][0]["geometry"] = {
                "type": "LineString",
                "coordinates": [[107.59, 16.46], [108, float("nan")], [108.2, 16.05]],
            }
            return r
        legs = transfer_segments(events("08:00: Xe Huế – Đà Nẵng."), PLACES, invalid_provider)
        self.assertIsNone(legs[0]["distance_km"])
        self.assertIsNone(legs[0]["duration_minutes"])
        self.assertEqual(legs[0]["status"], "ROAD_DATA_UNAVAILABLE")
        self.assertNotIn("route_geometry", legs[0])
