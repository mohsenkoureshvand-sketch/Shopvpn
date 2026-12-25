import unittest
from inbound_choice import saved_ids, toggled


class InboundChoiceTest(unittest.TestCase):
    def test_choice(self):
        self.assertEqual(saved_ids({"xui_inbound_ids": None, "xui_inbound_id": 3}), [3])
        self.assertEqual(saved_ids({"xui_inbound_ids": "[]", "xui_inbound_id": 0}), [])
        self.assertEqual(toggled([1], 2), [1, 2])
        self.assertEqual(toggled([1, 2], 1), [2])
        self.assertEqual(toggled([1], 2, single=True), [2])


if __name__ == "__main__":
    unittest.main()
