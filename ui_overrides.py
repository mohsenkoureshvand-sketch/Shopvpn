# -*- coding: utf-8 -*-
"""Per-button overrides (style, label, visibility) and extra buttons. No aiogram import."""
import json
import re

STYLES = ("primary", "success", "danger")

# متن فعلی دکمه‌ی منوی اصلی -> کلید ثابت آن؛ تا تغییر متن از پنل مدیریت تنظیم‌ها را گم نکند
ALIASES = {}
REPLY_MENU, INLINE_MENU = "reply:menu", "menu"


def set_aliases(aliases: dict) -> None:
    ALIASES.clear()
    ALIASES.update(aliases)


def raw_key(btn: dict) -> str:
    if btn.get("callback_data"):
        return "cb:" + btn["callback_data"]
    if btn.get("url"):
        return "url:" + btn["url"].split("?")[0]
    if btn.get("web_app"):
        return "web:" + btn["web_app"].get("url", "").split("?")[0]
    text = btn.get("text", "")
    return "txt:" + ALIASES.get(text, text)


def pattern_key(key: str) -> str:
    """Numbers become '#', so prod:12 and prod:99 can share one rule."""
    return re.sub(r"\d+", "#", key) if key.startswith("cb:") else key


def init(db) -> None:
    with db._get_conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS ui_rules (key TEXT PRIMARY KEY, style TEXT, label TEXT, hidden INTEGER DEFAULT 0)")
        c.execute("CREATE TABLE IF NOT EXISTS ui_extra (id INTEGER PRIMARY KEY, screen TEXT, text TEXT, kind TEXT, value TEXT, style TEXT)")

        c.execute("CREATE TABLE IF NOT EXISTS ui_layout (screen TEXT PRIMARY KEY, ord TEXT, cols TEXT)")


def get_layout(db, screen: str) -> dict:
    with db._get_conn() as c:
        r = c.execute("SELECT ord, cols FROM ui_layout WHERE screen=?", (screen,)).fetchone()
    return {"order": json.loads(r[0] or "[]"), "cols": r[1] or ""} if r else {"order": [], "cols": ""}


def set_layout(db, screen: str, order: list, cols: str) -> None:
    with db._get_conn() as c:
        c.execute("INSERT OR REPLACE INTO ui_layout (screen, ord, cols) VALUES (?, ?, ?)",
                  (screen, json.dumps(order, ensure_ascii=False), cols))


def parse_cols(text: str) -> str:
    """'3 2 1' (Persian digits allowed) -> '3,2,1'. Returns '' if invalid. Telegram allows 1..8."""
    parts = re.split(r"[\s,\u060c-]+", text.strip())
    if parts and all(p.isdecimal() and 1 <= int(p) <= 8 for p in parts):
        return ",".join(str(int(p)) for p in parts)
    return ""


def arrange(rows: list, layout: dict) -> list:
    """Reorder buttons and regroup them; the last number of the pattern repeats."""
    if not layout or not (layout["order"] or layout["cols"]):
        return rows
    flat = [b for r in rows for b in r]
    if layout["order"]:
        rank = {k: i for i, k in enumerate(layout["order"])}
        flat.sort(key=lambda b: rank.get(raw_key(b), len(rank)))  # stable: new buttons go last
    if not layout["cols"]:
        it = iter(flat)
        return [[next(it) for _ in r] for r in rows]
    sizes = [int(n) for n in layout["cols"].split(",")]
    out, i = [], 0
    while flat:
        n = sizes[min(i, len(sizes) - 1)]
        out.append(flat[:n])
        flat, i = flat[n:], i + 1
    return out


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


DELIVERY = {"dlv:": "dlv:sale", "dlvt:": "dlv:test"}
# متن این دکمه‌ها از خود سرویس می‌آید (زمان/حجم) و هرگز نباید با متن ثابت عوض شود
VALUE_KEYS = {"cb:dlv:tv", "cb:dlv:vv", "cb:dlvt:tv", "cb:dlvt:vv"}


def find_rule(rules: dict, screen: str, key: str) -> dict:
    """تنظیم هر صفحه جداست. تنظیم‌های قدیمیِ بدون صفحه به‌عنوان پیش‌فرض می‌مانند،
    جز روی پیام تحویل. تنظیم دقیق بر «همه‌ی مشابه‌ها» مقدم است."""
    names = [pattern_key(key), key]
    keys = [] if screen.startswith("dlv:") else list(names)
    keys += [f"{screen}|{k}" for k in names]
    rule = {}
    for k in keys:
        rule.update({n: v for n, v in rules.get(k, {}).items() if v is not None})
    return rule


def screen_id(rows: list, inline: bool = True) -> str:
    # صفحه‌ی منوی اصلی با هر متن و ترتیبی همان صفحه است
    if inline and any(b.get("callback_data", "").startswith("mm:") for row in rows for b in row):
        return INLINE_MENU
    if not inline and any(b.get("text", "") in ALIASES for row in rows for b in row):
        return REPLY_MENU
    if inline and any(b.get("callback_data", "").startswith("ptb:") for row in rows for b in row):
        return "products"
    if inline:
        for row in rows:
            for b in row:
                for prefix, name in DELIVERY.items():
                    if b.get("callback_data", "").startswith(prefix):
                        return name
    for row in rows:
        for b in row:
            return ("" if inline else "reply:") + pattern_key(raw_key(b))
    return ""


def extra_button(e: dict, inline: bool = True) -> dict:
    b = {"text": e["text"]}
    if inline:
        b["url" if e["kind"] == "url" else "callback_data"] = e["value"]
    if e["style"] in STYLES:
        b["style"] = e["style"]
    return b


def _old_menu_screen(screen: str) -> str:
    if screen.startswith("reply:txt:"):
        return REPLY_MENU
    if screen.startswith("cb:mm:"):
        return INLINE_MENU
    return ""


def migrate_menu_rules(db, aliases: dict) -> None:
    """تنظیم‌هایی را که با متن قدیمی دکمه‌ها ذخیره شده بودند به کلید ثابت می‌برد (بی‌خطر در تکرار)."""
    with db._get_conn() as c:
        rules = c.execute("SELECT key, style, label, hidden FROM ui_rules WHERE key LIKE 'reply:txt:%' "
                          "OR key LIKE 'cb:mm:%|%' ORDER BY rowid").fetchall()
        layouts = c.execute("SELECT screen, ord, cols FROM ui_layout WHERE screen LIKE 'reply:txt:%' "
                            "OR screen LIKE 'cb:mm:%'").fetchall()
        aliases = dict(aliases)
        parsed = []
        for key, style, label, hidden in rules:
            screen, sep, button = key.partition("|txt:")
            if sep:
                button = "txt:" + button
            else:
                screen, _, button = key.partition("|")
            if _old_menu_screen(screen):
                parsed.append((key, _old_menu_screen(screen), button, style, label, hidden))
        # دکمه‌ای که متنش قبلاً عوض شده: اگر فقط یک متن ناشناس و یک دکمه‌ی بی‌تنظیم مانده، همان است
        texts = [p[2][4:] for p in parsed if p[1] == REPLY_MENU and p[2].startswith("txt:")]
        unknown = {t for t in texts if t not in aliases and not t.startswith("menu.")}
        unused = set(aliases.values()) - {aliases[t] for t in texts if t in aliases}
        unused_shown = [k for k in unused if k in ("menu.btn_buy", "menu.btn_test", "menu.btn_my_orders",
                                                  "menu.btn_referral", "menu.btn_contact")]
        if len(unknown) == 1 and len(unused_shown) == 1:
            aliases[unknown.pop()] = unused_shown[0]

        def stable(button: str) -> str:
            return "txt:" + aliases.get(button[4:], button[4:]) if button.startswith("txt:") else button

        for old, screen, button, style, label, hidden in parsed:
            button = stable(button)
            if screen == REPLY_MENU and not button.startswith("txt:menu."):
                continue  # متن ناشناس می‌ماند؛ چیزی پاک نمی‌شود
            new = f"{screen}|{button}"
            c.execute("INSERT OR IGNORE INTO ui_rules (key) VALUES (?)", (new,))
            c.execute("UPDATE ui_rules SET style=COALESCE(?, style), label=COALESCE(?, label), "
                      "hidden=COALESCE(?, hidden) WHERE key=?", (style, label, hidden, new))
            c.execute("DELETE FROM ui_rules WHERE key=?", (old,))
        for old, ord_json, cols in layouts:
            screen = _old_menu_screen(old)
            order = [stable(k) for k in json.loads(ord_json or "[]")]
            c.execute("INSERT OR IGNORE INTO ui_layout (screen, ord, cols) VALUES (?, ?, ?)",
                      (screen, json.dumps(order, ensure_ascii=False), cols))
            c.execute("DELETE FROM ui_layout WHERE screen=?", (old,))
        c.execute("UPDATE ui_extra SET screen=? WHERE screen LIKE 'reply:txt:%'", (REPLY_MENU,))
        c.execute("UPDATE ui_extra SET screen=? WHERE screen LIKE 'cb:mm:%'", (INLINE_MENU,))


def apply(rows: list, rules: dict, extra: list, inline: bool = True, layout: dict = None) -> list:
    """rows: list of rows of button dicts (as sent to Telegram). Returns a new list."""
    sid = screen_id(rows, inline)
    out = []
    for row in rows:
        new_row = []
        for b in row:
            key = raw_key(b)
            rule = find_rule(rules, sid, key)
            if rule.get("hidden"):
                continue
            b = dict(b)
            # سه خانه‌ی هر محصول یک callback دارند؛ متن و رنگ جدول دست‌نخورده می‌ماند
            if sid == "products" and key.startswith("cb:prod:"):
                new_row.append(b)
                continue
            if rule.get("style") == "none":
                b.pop("style", None)
            elif rule.get("style") in STYLES:
                b["style"] = rule["style"]
            # renaming a reply-keyboard button would break the handler that matches its text
            if inline and rule.get("label") and key not in VALUE_KEYS:
                b["text"] = rule["label"]
            new_row.append(b)
        if new_row:
            out.append(new_row)
    out += [[extra_button(e, inline)] for e in extra if e["screen"] == sid]
    return out if sid == "products" else arrange(out, layout)
