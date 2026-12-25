# -*- coding: utf-8 -*-
"""چیدمان جدولی محصولات: قیمت | کاربر | حجم (بدون وابستگی به aiogram)."""

HEADER = (("price", "قیمت 💰", "success"), ("user", "کاربر 👤", "danger"), ("vol", "حجم 🌐", "success"))


def _get(p, key):
    return p[key] if key in p.keys() and p[key] is not None else None


def cells(products: list) -> list:
    """برای هر محصول: (متن، رنگ) سه خانه به ترتیب چپ به راست."""
    raw = []
    for p in products:
        auto = bool(_get(p, "is_auto_provision"))
        gb = _get(p, "auto_provision_volume_gb")
        if auto and gb:
            volume = f"{float(gb):g} گیگ"
        elif auto and gb == 0:
            volume = "نامحدود"
        else:
            volume = str(p["name"])  # محصول دستی: حجم جداگانه ثبت نشده
        base = _get(p, "base_users")
        users = (f"{int(base)} کاربر" if base else "نامحدود ⚡️") if auto else "—"
        raw.append((p, auto, volume, users))
    seen = [(v, u) for _p, _a, v, u in raw]
    out = []
    for p, auto, volume, users in raw:
        unlimited = volume.startswith("نامحدود")
        days = _get(p, "duration_days")
        if auto and days and seen.count((volume, users)) > 1:  # تا دو ردیف یکسان دیده نشوند
            volume += f" | {int(days)} روز"
        own = _get(p, "btn_style")
        if own in ("primary", "success", "danger"):
            colors = (own, own, own)
        else:
            colors = ("danger",) * 3 if unlimited else ("success", "danger", "success")
        out.append([(f"{int(p['price']):,} تومان", colors[0]), (users, colors[1]), (volume, colors[2])])
    return out
