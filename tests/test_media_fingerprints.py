import unittest
from copy import deepcopy
from unittest.mock import patch
from media_warehouse import media_dhash64, media_dhash_distance, media_duplicate_review, retained_media_sha256

def row(media_id,entity_id,url):
    return {"media_id":media_id,"entity_id":entity_id,"source_url":url}

FILE="https://commons.wikimedia.org/wiki/File:Test_photo.jpg"

class MediaFingerprintTests(unittest.TestCase):
    def test_dhash_constant_and_direction(self):
        self.assertEqual(media_dhash64([[50]*9 for _ in range(8)]),"0000000000000000")
        self.assertEqual(media_dhash64([list(range(8,-1,-1)) for _ in range(8)]),"ffffffffffffffff")
    def test_invalid_samples(self):
        for sample in ([],[[0]*8 for _ in range(8)],[[True]*9 for _ in range(8)],[[256]*9 for _ in range(8)]):
            with self.assertRaises(ValueError):
                media_dhash64(sample)
    def test_distance(self):
        self.assertEqual(media_dhash_distance("0000000000000000","0000000000000003"),2)
        with self.assertRaises(ValueError):
            media_dhash_distance("bad","0000000000000000")
    def test_file_alias_review_cross_entity(self):
        records=[row("a","poi:a",FILE),row("b","poi:b","https://commons.wikimedia.org/wiki/File:Test%20photo.jpg")]
        before=deepcopy(records)
        result=media_duplicate_review(records)
        self.assertEqual(records,before)
        self.assertEqual(len(result["source_file_groups"]),1)
        self.assertEqual(result["cross_entity_group_count"],1)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["identity_verified"])
        self.assertEqual(result["pixel_checks_performed"],0)
    def test_category_not_file(self):
        records=[row("a","poi:a","https://commons.wikimedia.org/wiki/Category:Test"),row("b","poi:b","https://commons.wikimedia.org/wiki/Category:Test")]
        self.assertEqual(media_duplicate_review(records)["source_file_groups"],[])
    def test_unbound_hash_not_trusted(self):
        record=row("a","poi:a",FILE)
        record["original_integrity_receipt"]={"sha256":"a"*64}
        self.assertIsNone(retained_media_sha256(record))
        self.assertEqual(media_duplicate_review([record])["retained_byte_hash_records"],0)
    def test_same_verified_bytes_review_only(self):
        records=[row("a","poi:a",FILE),row("b","poi:b","https://commons.wikimedia.org/wiki/File:Other.jpg")]
        with patch("media_warehouse.retained_media_sha256",return_value="a"*64):
            result=media_duplicate_review(records)
        self.assertEqual(len(result["byte_hash_groups"]),1)
        self.assertEqual(result["source_file_groups"],[])
        self.assertEqual(result["perceptual_scan"],"NOT_RUN_NO_DECODED_THUMBNAILS")
    def test_duplicate_inventory_id_rejected(self):
        with self.assertRaises(ValueError):
            media_duplicate_review([row("a","poi:a",FILE),row("a","poi:b",FILE)])
if __name__=="__main__":
    unittest.main()
