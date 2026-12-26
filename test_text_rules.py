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

    def test_original_is_never_lost(self):
        original = "Title\n\nlink:\nhttps://t.me/x\ncount: 3"
        v = {"{count}": "3"}
        stored = t.merge(None, "title", "COOL")
        stored = t.merge(stored, "bottom", "n={count} {original}")
        self.assertEqual(t.compose(stored, v, original, False),
                         "COOL\n\nlink:\nhttps://t.me/x\ncount: 3\n\nn=3")
        # متن قدیمی: بالای متن اصلی
        self.assertEqual(t.compose("old", v, original, False), "old\n\n" + original)
        self.assertEqual(t.compose("a {original} b", v, "o", False), "a o b")
        # خط اولِ دارای مقدار خودکار جایگزین نمی‌شود
        self.assertEqual(t.compose(t.merge(None, "title", "T"), v, "count: 3\nx", False), "T\n\ncount: 3\nx")
        self.assertEqual(t.compose_rich(stored, v, "<table></table>"), "<p>COOL</p><table></table><p>n=3 </p>".replace(" </p>", "</p>"))


if __name__ == "__main__":
    unittest.main()
