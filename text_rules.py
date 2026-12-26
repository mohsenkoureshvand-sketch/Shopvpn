# -*- coding: utf-8 -*-
"""متن دلخواه هر بخش و متغیرهایش (بدون وابستگی به aiogram)."""
import html
import re

import sticker_rules

VARIABLES = {
    "{name}": "نام کاربر", "{link}": "لینک دعوت", "{count}": "تعداد زیرمجموعه",
    "{credit}": "موجودی کیف پول", "{percent}": "درصد پورسانت", "{bonus}": "پاداش هر دعوت",
    "{threshold}": "تعداد دعوت برای کانفیگ رایگان", "{original}": "متن اصلی ربات",
}


def init(db) -> None:
    with db._get_conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS ui_texts (trigger TEXT PRIMARY KEY, html TEXT, title TEXT)")


def save(db, key: str, value: str, title: str) -> None:
    init(db)
    with db._get_conn() as c:
        c.execute("INSERT OR REPLACE INTO ui_texts (trigger, html, title) VALUES (?, ?, ?)", (key, value, title))


def delete(db, key: str) -> None:
    init(db)
    with db._get_conn() as c:
        c.execute("DELETE FROM ui_texts WHERE trigger=?", (key,))


def all_rows(db) -> list:
    init(db)
    with db._get_conn() as c:
        return [(r[0], r[1], r[2]) for r in c.execute("SELECT trigger, html, title FROM ui_texts ORDER BY rowid")]


def find(db, key: str):
    texts = {k: v for k, v, _ in all_rows(db)}
    return texts.get(key) or texts.get(sticker_rules.pattern(key))


def values(db, user_id: int, name: str, bot_username: str) -> dict:
    """مقادیر متغیرها (همه برای HTML امن‌اند)."""
    def number(raw):
        try:
            return f"{int(float(raw)):,}"
        except (TypeError, ValueError):
            return "0"

    try:
        stats = db.get_referral_stats(user_id)
    except Exception:
        stats = {"count": 0, "credit": 0}
    return {
        "{name}": html.escape(name or ""),
        "{link}": f"https://t.me/{bot_username}?start=ref{user_id}",
        "{count}": str(stats["count"]),
        "{credit}": number(stats["credit"]),
        "{percent}": html.escape(str(db.get_setting("referral_percent", "10"))),
        "{bonus}": number(db.get_setting("referral_invite_bonus_amount", "0")),
        "{threshold}": html.escape(str(db.get_setting("referral_free_config_threshold", "10"))),
    }


def render(template: str, variables: dict, original: str, original_is_html: bool) -> str:
    variables = dict(variables)
    variables["{original}"] = (original or "") if original_is_html else html.escape(original or "")
    # یک‌بار جایگزینی، تا محتوای متغیرها دوباره تفسیر نشود
    return re.sub(r"\{[a-z]+\}", lambda m: variables.get(m.group(0), m.group(0)), template)
