# -*- coding: utf-8 -*-
"""Per-button overrides (style, label, visibility) and extra buttons. No aiogram import."""
import re

STYLES = ("primary", "success", "danger")


def raw_key(btn: dict) -> str:
    if btn.get("callback_data"):
        return "cb:" + btn["callback_data"]
    if btn.get("url"):
        return "url:" + btn["url"].split("?")[0]
    if btn.get("web_app"):
        return "web:" + btn["web_app"].get("url", "").split("?")[0]
    return "txt:" + btn.get("text", "")


def pattern_key(key: str) -> str:
    """Numbers become '#', so prod:12 and prod:99 can share one rule."""
    return re.sub(r"\d+", "#", key) if key.startswith("cb:") else key


def init(db) -> None:
    with db._get_conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS ui_rules (key TEXT PRIMARY KEY, style TEXT, label TEXT, hidden INTEGER DEFAULT 0)")
        c.execute("CREATE TABLE IF NOT EXISTS ui_extra (id INTEGER PRIMARY KEY, screen TEXT, text TEXT, kind TEXT, value TEXT, style TEXT)")


def load(db):
    with db._get_conn() as c:
        rules = {r[0]: {"style": r[1], "label": r[2], "hidden": r[3]} for r in c.execute("SELECT key, style, label, hidden FROM ui_rules")}
        extra = [{"id": r[0], "screen": r[1], "text": r[2], "kind": r[3], "value": r[4], "style": r[5]}
                 for r in c.execute("SELECT id, screen, text, kind, value, style FROM ui_extra ORDER BY id")]
    return rules, extra


def set_rule(db, key: str, **changes) -> None:
    assert set(changes) <= {"style", "label", "hidden"}
    with db._get_conn() as c:
        c.execute("INSERT OR IGNORE INTO ui_rules (key) VALUES (?)", (key,))
        for col, val in changes.items():
            c.execute(f"UPDATE ui_rules SET {col}=? WHERE key=?", (val, key))


def screen_id(rows: list) -> str:
    for row in rows:
        for b in row:
            return pattern_key(raw_key(b))
    return ""


def apply(rows: list, rules: dict, extra: list, inline: bool = True) -> list:
    """rows: list of rows of button dicts (as sent to Telegram). Returns a new list."""
    out = []
    for row in rows:
        new_row = []
        for b in row:
            key = raw_key(b)
            rule = {}
            for k in (pattern_key(key), key):  # the exact rule wins
                rule.update({n: v for n, v in rules.get(k, {}).items() if v is not None})
            if rule.get("hidden"):
                continue
            b = dict(b)
            if rule.get("style") == "none":
                b.pop("style", None)
            elif rule.get("style") in STYLES:
                b["style"] = rule["style"]
            # renaming a reply-keyboard button would break the handler that matches its text
            if inline and rule.get("label"):
                b["text"] = rule["label"]
            new_row.append(b)
        if new_row:
            out.append(new_row)
    if inline:
        sid = screen_id(rows)
        for e in extra:
            if e["screen"] == sid:
                b = {"text": e["text"], ("url" if e["kind"] == "url" else "callback_data"): e["value"]}
                if e["style"] in STYLES:
                    b["style"] = e["style"]
                out.append([b])
    return out
