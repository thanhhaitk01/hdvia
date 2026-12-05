import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import coordinate_acquisition as ca


class CoordinateAcquisitionRateLimitTests(unittest.TestCase):
    def test_nominatim_result_requires_explicit_vietnam_country_code(self):
        payload = [
            {"lat":"35.0","lon":"-80.0","display_name":"Da Nang, USA",
             "address":{"country_code":"us"}},
            {"lat":"16.05","lon":"108.20","display_name":"Đà Nẵng, Việt Nam",
             "address":{"country_code":"vn"}},
        ]
        with patch("coordinate_acquisition.urllib.request.urlopen") as open_url:
            class Response:
                def __enter__(self): return self
                def __exit__(self,*args): return False
                def read(self): return json.dumps(payload).encode()
            open_url.return_value=Response()
            result=ca._geocode_osm("Đà Nẵng")
        self.assertEqual(result["provider"],"osm_nominatim")
        self.assertAlmostEqual(result["lat"],16.05)

    def test_coordinate_batch_respects_minimum_nominatim_interval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            warehouse=root/"data"/"warehouse"
            warehouse.mkdir(parents=True)
            index=warehouse/"coordinate_index.json"
            original=(ca.ROOT,ca.WAREHOUSE,ca.INDEX,ca.MAX_TARGETS)
            ca.ROOT=root; ca.WAREHOUSE=warehouse; ca.INDEX=index; ca.MAX_TARGETS=2
            try:
                with patch.object(ca,"_collect_targets",return_value={
                    "a":{"name":"A"},
                }), patch.object(ca,"_resolve",return_value={
                    "lat":16.0,"lon":108.0,"source":"open_meteo+osm","confidence":"HIGH"
                }), patch.object(ca.time,"sleep") as sleep:
                    result=ca.main()
                self.assertEqual(result["new_coordinates"],1)
                sleep.assert_called_once_with(ca.NOMINATIM_MIN_INTERVAL_SECONDS)
                self.assertGreaterEqual(ca.NOMINATIM_MIN_INTERVAL_SECONDS,1.0)
            finally:
                ca.ROOT,ca.WAREHOUSE,ca.INDEX,ca.MAX_TARGETS=original


if __name__ == "__main__":
    unittest.main()
