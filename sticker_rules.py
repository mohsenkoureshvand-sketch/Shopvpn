# -*- coding: utf-8 -*-
"""ذخیره‌ی استیکر هر بخش (بدون وابستگی به aiogram)."""
import re

DELIVERY = {"delivery:sale": "بعد از خرید", "delivery:test": "بعد از کانفیگ تست"}


def init(db) -> None:
    with db._get_conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS ui_stickers (trigger TEXT PRIMARY KEY, file_id TEXT, title TEXT)")


def message_key(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("/"):
        text = text.split()[0].split("@")[0].lower()  # /start ref123 -> /start
    return "txt:" + text if text else ""


def callback_key(data: str) -> str:
    return "cb:" + data if data else ""


def pattern(key: str) -> str:
    """همه‌ی پلن‌ها/محصولات مشابه: cb:prod:12 -> cb:prod:#"""
    return re.sub(r"\d+", "#", key) if key.startswith("cb:") else key


def save(db, key: str, file_id: str, title: str) -> None:
    init(db)
    with db._get_conn() as c:
        c.execute("INSERT OR REPLACE INTO ui_stickers (trigger, file_id, title) VALUES (?, ?, ?)", (key, file_id, title))


def delete(db, key: str) -> None:
    init(db)
    with db._get_conn() as c:
        c.execute("DELETE FROM ui_stickers WHERE trigger=?", (key,))


def all_rows(db) -> list:
    init(db)
    with db._get_conn() as c:
        return [(r[0], r[1], r[2]) for r in c.execute("SELECT trigger, file_id, title FROM ui_stickers ORDER BY rowid")]


def find(db, key: str):
    """استیکر دقیقِ همین دکمه، وگرنه استیکر «همه‌ی مشابه‌ها»."""
    stickers = {k: f for k, f, _ in all_rows(db)}
    return stickers.get(key) or stickers.get(pattern(key))
