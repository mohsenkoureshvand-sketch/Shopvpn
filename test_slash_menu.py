import unittest
import slash_menu as sm


class Db:
    def get_setting(self, key, default=""):
        return {"btn_my_orders": "🧾 حساب کاربری من"}.get(key, default)


class SlashMenuTest(unittest.TestCase):
    def test_entries(self):
        items = [("btn_test", "💎 تست رایگان", ""), ("btn_buy", "🛍 خرید", "")]
        self.assertEqual([c for c, _ in sm.entries(items, set())], ["start"])
        self.assertEqual([c for c, _ in sm.entries(items, {"btn_buy"})], ["start", "buy"])

    def test_button_text(self):
        self.assertEqual(sm.button_text(Db(), "/account@my_bot"), "🧾 حساب کاربری من")
        for text in ("/admin", "/start", "سلام", "/account 5"):
            self.assertIsNone(sm.button_text(Db(), text))


if __name__ == "__main__":
    unittest.main()
