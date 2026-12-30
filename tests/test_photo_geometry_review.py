"""Offline review using packaged photos. No generated image fixtures."""
import unittest
from dataclasses import replace
from unittest.mock import patch

import answer_photos as photos
from qa import photo_geometry_review as geometry


def jpeg(photo):
    return (photos.PHOTO_DIR / (photo.asset_sha256 + ".jpg")).read_bytes()


class OptionalReview(unittest.TestCase):
    def test_unavailable_dependencies_do_not_open_any_photo(self):
        with patch.object(geometry, "np", None), patch.object(photos, "_available") as check:
            result = geometry.compare_photo_geometry(None, b"")
            self.assertEqual(result["status"], "DEPENDENCIES_UNAVAILABLE")
            self.assertFalse(result["publication_authorized"])
            check.assert_not_called()


@unittest.skipIf(geometry.np is None, "Optional NumPy, SciPy and Pillow required")
class PhotoGeometryReview(unittest.TestCase):
    def setUp(self):
        self.photo = photos.CATALOGUE[0]
        self.raw = jpeg(self.photo)
        index = patch.object(photos.warehouse, "_read_index", return_value=({"records": []}, b""))
        index.start()
        self.addCleanup(index.stop)

    def test_identical_reviewed_photo_only_flags_overlap(self):
        result = geometry.compare_photo_geometry(self.photo, self.raw)
        self.assertEqual(result["status"], "GEOMETRIC_OVERLAP_REVIEW")
        self.assertGreaterEqual(result["inliers"], 12)
        self.assertEqual(result["inlier_ratio"], 1.0)
        self.assertFalse(result["identity_verified"])
        self.assertFalse(result["publication_authorized"])

    def test_other_landmarks_do_not_gain_identity(self):
        for other in photos.CATALOGUE[1:4]:
            with self.subTest(other=other.name):
                result = geometry.compare_photo_geometry(self.photo, jpeg(other))
                self.assertEqual(result["status"], "INSUFFICIENT_GEOMETRIC_EVIDENCE")
                self.assertFalse(result["identity_verified"])
                self.assertFalse(result["publication_authorized"])

    def test_held_or_unregistered_reference_stops_before_decode(self):
        with patch.object(geometry, "_features") as features:
            for item in (None, replace(self.photo, name="Unregistered")):
                self.assertEqual(geometry.compare_photo_geometry(item, self.raw)["status"], "REFERENCE_UNAVAILABLE")
            row = {"asset_sha256": self.photo.asset_sha256, "status": "REVOKED"}
            with patch.object(photos.warehouse, "_read_index", return_value=({"records": [row]}, b"")):
                result = geometry.compare_photo_geometry(self.photo, self.raw)
                self.assertEqual(result["status"], "REFERENCE_UNAVAILABLE")
            features.assert_not_called()

    def test_input_bounds_apply_before_decoding(self):
        with patch.object(geometry.Image, "open") as opened:
            for raw in (None, "https://example.org/x.jpg", self.raw[:-2], self.raw * (geometry.MAX_INPUT // len(self.raw) + 1)):
                with self.assertRaises(ValueError):
                    geometry._features(raw)
            opened.assert_not_called()
        with patch.object(geometry, "MAX_PIXELS", 100), self.assertRaises(ValueError):
            geometry._features(self.raw)
        result = geometry.compare_photo_geometry(self.photo, self.raw[:4] + self.raw[-2:])
        self.assertEqual(result["status"], "INVALID_CANDIDATE")

    def test_consensus_ignores_outliers_and_rejects_local_cluster(self):
        points = geometry.np.array([x + y * 1j for x in range(0, 200, 40) for y in range(0, 200, 40)])
        shifted = points * (1.05 + 0.1j) + 25 - 9j
        shifted[:4] += 85
        self.assertEqual(geometry._consensus(points, shifted), (21, True))
        self.assertFalse(geometry._consensus(points / 5, points / 5)[1])
