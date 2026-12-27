# -*- coding: utf-8 -*-
"""تخفیف خرید اول: روی یک عدد از اولین خرید کاربر (بدون وابستگی به aiogram)."""

KEY = "first_buy_discount_percent"
MAX_PERCENT = 90
TITLE, ICON = "خرید اول", "🎁"


def percent(db) -> int:
    try:
        value = int(db.get_setting(KEY, "0") or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, min(MAX_PERCENT, value))


def set_percent(db, value: int) -> None:
    db.set_setting(KEY, str(max(0, min(MAX_PERCENT, int(value)))))


def has_bought(db, user_id: int) -> bool:
    # سفارش نیمه‌کاره‌ی بدون رسید حساب نمی‌شود تا کاربر تخفیفش را از دست ندهد
    with db._get_conn() as conn:
        return conn.execute(
            "SELECT 1 FROM orders WHERE user_id=? AND COALESCE(base_price,0)>0 AND "
            "(status IN ('approved','processing') OR (status='pending' AND receipt_file_id IS NOT NULL)) LIMIT 1",
            (user_id,),
        ).fetchone() is not None


def percent_for(db, user_id: int) -> int:
    """درصد تخفیف این کاربر؛ 0 یعنی مشمول نیست."""
    value = percent(db)
    return value if value and not has_bought(db, user_id) else 0


def discounted(price: int, pct: int) -> int:
    return int(price) - int(price) * pct // 100


def price_info(db, user_id: int, unit_price: int, quantity: int = 1) -> dict:
    """مثل get_tier_price_info؛ تخفیف سطح نمایندگی اولویت دارد."""
    info = db.get_tier_price_info(user_id, unit_price, quantity)
    if info["amount"] > 0 or info["title"]:
        return info
    pct = percent_for(db, user_id)
    if not pct:
        return info
    amount = int(unit_price) * pct // 100
    info.update(percent=pct, amount=amount, total_after=info["total"] - amount,
                title=TITLE, icon=ICON, first_buy=True)
    return info
