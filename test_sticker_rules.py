import contextlib
import sqlite3
import unittest

import sticker_rules as r


class Db:
    def __init__(self):
        self.c = sqlite3.connect(":memory:")

    @contextlib.contextmanager
    def _get_conn(self):
        yield self.c


class StickerRulesTest(unittest.TestCase):
    def test_keys_and_lookup(self):
        db = Db()
        self.assertEqual(r.message_key("/start abc"), "txt:/start")
        r.save(db, r.pattern("cb:prod:5"), "ALL", "plans")
        r.save(db, "cb:prod:7", "ONE", "vip")
        self.assertEqual(r.find(db, "cb:prod:9"), "ALL")
        self.assertEqual(r.find(db, "cb:prod:7"), "ONE")
        r.delete(db, "cb:prod:#")
        self.assertIsNone(r.find(db, "cb:prod:9"))


if __name__ == "__main__":
    unittest.main()
