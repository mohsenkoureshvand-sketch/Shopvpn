# -*- coding: utf-8 -*-
"""منوی «/» برابر با دکمه‌های منوی اصلی؛ /source به‌خاطر بند ۶ لایسنس همیشه می‌ماند."""
import re

# کلید دکمه‌ی منوی اصلی -> دستور
COMMANDS = {
    "btn_buy": "buy", "btn_test": "test", "btn_my_orders": "account", "btn_tutorial": "tutorial",
    "btn_referral": "invite", "btn_wheel": "wheel", "btn_contact": "support",
    "btn_reseller_tiers": "agency", "btn_reseller_panel": "agent", "btn_reseller_request": "agency2",
    "btn_commission_reseller_request": "agency3", "btn_admin_panel": "admin",
}


def _plain(text: str) -> str:
    """متن بدون ایموجی و فاصله، برای تطبیق دکمه‌ی خاموش‌شده."""
    return re.sub(r"[\W_]+", "", re.sub(r"<[^>]+>", "", text or ""))


def entries(items: list, hidden_texts=()) -> list:
    """items: خروجی keyboards._menu_items؛ خروجی: [(command, description)]."""
    hidden = {_plain(t) for t in hidden_texts}
    out = [("start", "شروع و منوی اصلی")]
    for key, text, _style in items:
        label = re.sub(r"<[^>]+>", "", text).strip()
        if key in COMMANDS and _plain(label) not in hidden:
            out.append((COMMANDS[key], (label if len(label) >= 3 else f"• {label}")[:256]))
    out.append(("source", "سورس‌کد و لایسنس"))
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
