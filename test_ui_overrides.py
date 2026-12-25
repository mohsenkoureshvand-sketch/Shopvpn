import unittest
import ui_overrides as ui


class UiOverridesTest(unittest.TestCase):
    rows = [[{"text": "A", "callback_data": "prod:1"}, {"text": "B", "callback_data": "prod:2"}]]

    def test_pattern_and_exact_rules(self):
        rules = {"cb:prod:#": {"style": "success"}, "cb:prod:2": {"style": "danger", "label": "Z"}}
        out = ui.apply(self.rows, rules, [])
        self.assertEqual([b["style"] for b in out[0]], ["success", "danger"])
        self.assertEqual(out[0][1]["text"], "Z")
        self.assertNotIn("style", self.rows[0][0])

    def test_hide_and_extra(self):
        extra = [{"screen": "cb:prod:#", "text": "L", "kind": "url", "value": "https://x.io", "style": None}]
        out = ui.apply(self.rows, {"cb:prod:#": {"hidden": 1}}, extra)
        self.assertEqual(out, [[{"text": "L", "url": "https://x.io"}]])

    def test_reply_keyboard_is_not_renamed(self):
        out = ui.apply([[{"text": "Buy"}]], {"txt:Buy": {"label": "X", "style": "primary"}}, [], inline=False)
        self.assertEqual(out, [[{"text": "Buy", "style": "primary"}]])

    def test_layout(self):
        rows = [[{"text": c, "callback_data": c}] for c in "abcde"]
        out = ui.apply(rows, {}, [], layout={"order": ["cb:c"], "cols": ui.parse_cols("۳ 2")})
        self.assertEqual([[b["text"] for b in r] for r in out], [["c", "a", "b"], ["d", "e"]])
        self.assertEqual(ui.parse_cols("9"), "")

    def test_bottom_menu(self):
        rows = [[{"text": "Buy"}], [{"text": "Help"}]]
        extra = [{"screen": "reply:txt:Buy", "text": "Site", "kind": "url", "value": "https://x.io", "style": None}]
        out = ui.apply(rows, {}, extra, inline=False, layout={"order": [], "cols": "1,2"})
        self.assertEqual(out, [[{"text": "Buy"}], [{"text": "Help"}, {"text": "Site"}]])

    def test_card_fallback(self):
        import delivery_styles as ds
        card = ds.fill_card({}, {}, {"duration_days": 30})
        self.assertEqual(card, {})
        card = ds.fill_card({"time": None}, {}, {"auto_provision_volume_gb": 5, "duration_days": 10})
        self.assertEqual(card, {"time": "10 روز", "volume": "5 گیگ"})

    def test_screens_do_not_affect_each_other(self):
        sale = [[{"text": "5 GB", "callback_data": "dlv:vv"}, {"text": "QR", "callback_data": "dlv:qr"}]]
        test = [[{"text": "100 MB", "callback_data": "dlvt:vv"}, {"text": "QR", "callback_data": "dlvt:qr"}]]
        rules = {"cb:dlv:vv": {"label": "old"}, "dlv:sale|cb:dlv:vv": {"label": "x"},
                 "dlv:sale|cb:dlv:qr": {"style": "danger"}}
        out = ui.apply(sale, rules, [])
        self.assertEqual(out[0][0]["text"], "5 GB")
        self.assertEqual(out[0][1]["style"], "danger")
        self.assertEqual(ui.apply(test, rules, []), test)
        a = [[{"text": "1", "callback_data": "a"}, {"text": "back", "callback_data": "back"}]]
        b = [[{"text": "2", "callback_data": "b"}, {"text": "back", "callback_data": "back"}]]
        only_a = {"cb:a|cb:back": {"hidden": 1}}
        self.assertEqual(len(ui.apply(a, only_a, [])[0]), 1)
        self.assertEqual(ui.apply(b, only_a, []), b)


if __name__ == "__main__":
    unittest.main()
