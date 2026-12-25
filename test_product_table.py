import unittest
import product_table as t
import ui_overrides as ui


def p(**kw):
    return {"name": "x", "price": 59000, "is_auto_provision": 1, "auto_provision_volume_gb": 10,
            "base_users": 0, "duration_days": 30, "btn_style": "", **kw}


class ProductTableTest(unittest.TestCase):
    def test_cells(self):
        rows = t.cells([p(), p(duration_days=60), p(auto_provision_volume_gb=0, base_users=2)])
        self.assertEqual(rows[0][2][0], "10 گیگ | 30 روز")
        self.assertEqual(rows[2], [("59,000 تومان", "danger"), ("2 کاربر", "danger"), ("نامحدود", "danger")])

    def test_editor_keeps_the_table(self):
        rows = [[{"text": "h", "callback_data": "ptb:h:vol"}],
                [{"text": "a", "callback_data": "prod:1", "style": "success"},
                 {"text": "b", "callback_data": "prod:1", "style": "danger"}]]
        rules = {"cb:prod:#": {"label": "Z", "style": "primary"}}
        out = ui.apply(rows, rules, [], layout={"order": [], "cols": "1"})
        self.assertEqual(out, rows)


if __name__ == "__main__":
    unittest.main()
