import unittest
from learning_candidate_ledger import source_delta


class TestSourceDelta(unittest.TestCase):
    row = dict(content_digest="a"*64, candidate_id="acq:"+"a"*20, source_id="wikimedia_vi",
               status="CANDIDATE", target="Huế", source="https://vi.wikipedia.org/wiki/Hue",
               content="private", address="private")

    def test_metadata_only_and_replay(self):
        self.assertEqual(source_delta([], [self.row]*2, ["Huế"]),
                         [dict(digest="a"*64, url=self.row["source"], target="Huế")])
        self.assertEqual(source_delta([self.row], [self.row], ["Huế"]), [])

    def test_ineligible(self):
        for change in [dict(source="https://vi.wikipedia.org.invalid/wiki/Hue"),
                       dict(target="private"), dict(status="APPROVED"), dict(source_id="other"),
                       dict(candidate_id="unrelated"), dict(source="https://vi.wikipedia.org/wiki/X?t=foo")]:
            self.assertEqual(source_delta([], [dict(self.row, **change)], ["Huế"]), [])

    def test_map(self):
        row = dict(self.row, source_id="nominatim_osm",
                   source="https://www.openstreetmap.org/?mlat=16.1&mlon=107.1#map=16/16.1/107.1")
        self.assertEqual(len(source_delta([], [row], ["Huế"])), 1)
