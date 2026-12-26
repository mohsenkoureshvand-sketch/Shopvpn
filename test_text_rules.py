import unittest

import text_rules as t
from test_sticker_rules import Db


class TextRulesTest(unittest.TestCase):
    def test_render_and_lookup(self):
        out = t.render("<b>{count}</b> {original} {x}", {"{count}": "3"}, "<a> {count}", False)
        self.assertEqual(out, "<b>3</b> &lt;a&gt; {count} {x}")
        db = Db()
        t.save(db, "cb:prod:#", "hi", "plans")
        self.assertEqual(t.find(db, "cb:prod:4"), "hi")
        t.delete(db, "cb:prod:#")
        self.assertIsNone(t.find(db, "cb:prod:4"))


if __name__ == "__main__":
    unittest.main()
