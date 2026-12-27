# -*- coding: utf-8 -*-
"""تخفیف خرید اول: روی یک عدد از اولین خرید کاربر (بدون وابستگی به aiogram).

هر پلن می‌تواند درصد خودش را داشته باشد؛ درصد «همه پلن‌ها» برای پلن‌هایی است که جداگانه تنظیم نشده‌اند.
"""
import json

KEY = "first_buy_discount_percent"   # درصد همه پلن‌ها
PLANS_KEY = "first_buy_plans"        # {شناسه پلن: درصد}؛ 0 یعنی این پلن تخفیف ندارد
TEXT_KEY = "first_buy_text"
MAX_PERCENT = 90
TITLE, ICON = "خرید اول", "🎁"
DEFAULT_TEXT = ("🎁 هدیه اولین خرید — پلن‌هایی که با علامت هدیه مشخص شده‌اند، "
                "برای اولین خرید شما تا {percent}٪ تخفیف ویژه دارند.")


def _clamp(value) -> int:
    try:
        return max(0, min(MAX_PERCENT, int(value)))
    except (TypeError, ValueError):
        return 0


def percent(db) -> int:
    return _clamp(db.get_setting(KEY, "0") or 0)


def plans(db) -> dict:
    try:
        data = json.loads(db.get_setting(PLANS_KEY, "") or "{}")
        return {int(k): _clamp(v) for k, v in data.items()}
    except (ValueError, TypeError, AttributeError):
        return {}


def set_percent(db, value: int) -> None:
    """برای همه پلن‌ها؛ تنظیم‌های تکی پاک می‌شوند."""
    db.set_setting(KEY, str(_clamp(value)))
    db.set_setting(PLANS_KEY, "{}")


def set_plan(db, product_id: int, value: int) -> None:
    data = plans(db)
    data[int(product_id)] = _clamp(value)
    db.set_setting(PLANS_KEY, json.dumps(data))


def plan_percent(db, product_id: int) -> int:
    return plans(db).get(int(product_id), percent(db))


def has_bought(db, user_id: int) -> bool:
    # سفارش نیمه‌کاره‌ی بدون رسید حساب نمی‌شود تا کاربر تخفیفش را از دست ندهد
    with db._get_conn() as conn:
        return conn.execute(
            "SELECT 1 FROM orders WHERE user_id=? AND COALESCE(base_price,0)>0 AND "
            "(status IN ('approved','processing') OR (status='pending' AND receipt_file_id IS NOT NULL)) LIMIT 1",
            (user_id,),
        ).fetchone() is not None


def offers(db, user_id: int, product_ids) -> dict:
    """{شناسه پلن: درصد} برای پلن‌هایی که این کاربر رویشان تخفیف دارد."""
    chosen, default = plans(db), percent(db)
    result = {int(i): chosen.get(int(i), default) for i in product_ids}
    result = {i: v for i, v in result.items() if v}
    return {} if not result or has_bought(db, user_id) else result


def header(db, found: dict) -> str:
    """متن هدیه‌ی بالای فهرست پلن‌ها؛ {percent} = بیشترین درصد همان فهرست."""
    if not found:
        return ""
    text = db.get_setting(TEXT_KEY, "") or DEFAULT_TEXT
    return text.replace("{percent}", str(max(found.values())))


def discounted(price: int, pct: int) -> int:
    return int(price) - int(price) * pct // 100


def price_info(db, user_id: int, unit_price: int, quantity: int, product_id: int) -> dict:
    """مثل get_tier_price_info؛ تخفیف سطح نمایندگی اولویت دارد."""
    info = db.get_tier_price_info(user_id, unit_price, quantity)
    if info["amount"] > 0 or info["title"]:
        return info
    pct = offers(db, user_id, [product_id]).get(int(product_id), 0)
    if not pct:
        return info
    amount = int(unit_price) * pct // 100
    info.update(percent=pct, amount=amount, total_after=info["total"] - amount,
                title=TITLE, icon=ICON, first_buy=True)
    return info
