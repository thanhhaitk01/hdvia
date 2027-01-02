import unittest

from chat_context import contextualize


class GroupLocalReferenceTest(unittest.TestCase):
    def test_local_reference_preserves_original_question(self):
        for group in ("Cát Bà", "Côn Đảo"):
            q = f"Quần đảo {group} thuộc thành phố nào và đảo nào lớn nhất ở đó?"
            self.assertEqual(contextualize(q, {}), (q, False, ""))

    def test_missing_group_still_needs_context(self):
        for q in ("Đảo nào lớn nhất ở đó?",
                  "Quần đảo này thuộc tỉnh nào và đảo nào lớn nhất ở đó?"):
            self.assertTrue(contextualize(q, {})[2])
