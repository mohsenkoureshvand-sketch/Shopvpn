# -*- coding: utf-8 -*-
"""منوی «/» کاربران: شروع + دکمه‌های انتخابی مالک."""
import re

# کلید دکمه‌ی منوی اصلی -> دستور
COMMANDS = {
    "btn_buy": "buy", "btn_test": "test", "btn_my_orders": "account", "btn_tutorial": "tutorial",
    "btn_referral": "invite", "btn_wheel": "wheel", "btn_contact": "support",
    "btn_reseller_tiers": "agency", "btn_reseller_panel": "agent", "btn_reseller_request": "agency2",
    "btn_commission_reseller_request": "agency3", "btn_admin_panel": "admin",
}


SETTING = "slash_menu_keys"  # کلیدهای روشن‌شده با ویرگول؛ خالی = فقط شروع


def chosen(db) -> set:
    return set(filter(None, (db.get_setting(SETTING, "") or "").split(",")))


def toggle(db, key: str) -> None:
    keys = chosen(db) ^ {key}
    db.set_setting(SETTING, ",".join(sorted(keys)))


def label(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "").strip()
    return (text if len(text) >= 3 else f"• {text}")[:256]


def entries(items: list, keys) -> list:
    """items: خروجی keyboards._menu_items؛ خروجی: [(command, description)]."""
    out = [("start", "شروع و منوی اصلی")]
    out += [(COMMANDS[k], label(t)) for k, t, _s in items if k in COMMANDS and k in keys]
    return out


def button_text(db, text: str):
    """«/account» -> متن دکمه‌ی متناظر تا هندلر خودِ دکمه اجرا شود؛ وگرنه None."""
    parts = (text or "").split()
    if len(parts) != 1 or not parts[0].startswith("/"):
        return None
    command = parts[0][1:].split("@")[0].lower()
    for key, name in COMMANDS.items():
        if name == command and name != "admin":
            return db.get_setting(key, "") or None
    return None
