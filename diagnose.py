# -*- coding: utf-8 -*-
"""عیب‌یابی اتصال یک سرویس: جمع‌کردن وضعیت از پنل و ساختن گزارش (بدون وابستگی به aiogram)."""
import asyncio
import html
import logging
import time

log = logging.getLogger("diagnose")
TIMEOUT = 15
GB = 1024 ** 3


async def _try(coro, what: str):
    try:
        return True, await asyncio.wait_for(coro, TIMEOUT)
    except Exception:
        log.warning("diagnose: %s failed", what, exc_info=True)
        return False, None


async def collect(server, enabled: bool, username: str, sub_url: str, get_provider, fetch_sub_info) -> dict:
    facts = {"enabled": enabled, "status": "", "used": None, "limit": None, "expires_at": None,
             "server_ok": None, "user_ok": None, "sub_ok": None, "online": None}
    if server and server["is_active"]:
        provider = get_provider(server)
        ok, usage = await _try(provider.get_user_usage(username), "usage")
        if ok and usage:
            facts.update(server_ok=True, user_ok=True, status=str(usage.get("status") or ""),
                         used=usage.get("used_bytes"), limit=usage.get("data_limit_bytes"),
                         expires_at=usage.get("expires_at"))
        else:  # سرور خراب است یا فقط همین کاربر پیدا نمی‌شود؟
            ok, result = await _try(provider.check_connection(), "connection")
            alive = ok and bool(result[0] if isinstance(result, tuple) else result)
            facts.update(server_ok=alive, user_ok=False if alive else None)
        if facts["server_ok"] and getattr(provider, "supports_online_status", False):
            ok, online = await _try(provider.is_client_online(username), "online")
            facts["online"] = bool(online) if ok else None
    elif server:
        facts["server_ok"] = False
    if sub_url:
        ok, info = await _try(fetch_sub_info(sub_url), "subscription")
        facts["sub_ok"] = bool(ok and info and info.get("ok"))
        if facts["sub_ok"]:
            if facts["used"] is None:
                facts["used"] = int(info.get("upload") or 0) + int(info.get("download") or 0)
                facts["limit"] = int(info.get("total") or 0)
            if not facts["expires_at"]:
                facts["expires_at"] = info.get("expire")
    return facts


def _gb(value) -> str:
    return f"{value / GB:.1f}".rstrip("0").rstrip(".")


def evaluate(f: dict, now: float = None) -> tuple:
    """(خط‌های بررسی، نتیجه، راهکار، کد مشکل)."""
    now = now or time.time()
    lines = []
    expired = f["status"] == "expired"
    if f["expires_at"]:
        left = f["expires_at"] - now
        expired = expired or left <= 0
        if not expired:
            days = int(left // 86400)
            lines.append(f"✅ زمان: {days} روز مانده" if days else f"⚠️ زمان: {max(1, int(left // 3600))} ساعت مانده")
    elif f["used"] is not None and not expired:
        lines.append("✅ زمان: نامحدود")
    if expired:
        lines.append("❌ زمان: تمام شده")

    full = f["status"] == "limited"
    if f["used"] is None:
        lines.append("❔ حجم: اطلاعاتی نرسید")
    elif f["limit"]:
        full = full or f["used"] >= f["limit"]
        lines.append(f"{'❌' if full else '✅'} حجم: {_gb(f['used'])} از {_gb(f['limit'])} گیگ مصرف شده")
    else:
        lines.append(f"✅ حجم: نامحدود ({_gb(f['used'])} گیگ مصرف شده)")

    lines.append({True: "✅ سرور: سالم", False: "❌ سرور: در دسترس نیست", None: "❔ سرور: نامشخص"}[f["server_ok"]])
    if f["sub_ok"] is not None:
        lines.append("✅ اشتراک: به‌روز" if f["sub_ok"] else "⚠️ اشتراک: پاسخی نداد")
    if f["online"] is not None:
        lines.append("🔌 آخرین اتصال: همین الان" if f["online"] else "🔌 وضعیت: الان متصل نیستی")

    disabled = not f["enabled"] or f["status"] == "disabled"
    if expired:
        return lines, "زمان سرویس تمام شده است.", "سرویس را تمدید کن؛ بعد در برنامه یک بار اشتراک را به‌روز کن.", "expired"
    if full:
        return lines, "حجم سرویس تمام شده است.", "سرویس را تمدید کن یا حجم اضافه بگیر، بعد اشتراک را به‌روز کن.", "full"
    if disabled:
        return lines, "این سرویس غیرفعال است.", "از صفحه‌ی سرویس آن را فعال کن. اگر خودت غیرفعالش نکرده‌ای، به پشتیبانی پیام بده.", "disabled"
    if f["server_ok"] is False:
        return lines, "مشکل از سمت سرور است، نه گوشی تو.", "چند دقیقه‌ی دیگر دوباره بررسی کن. اگر درست نشد، دکمه‌ی گزارش را بزن.", "server"
    if f["user_ok"] is False:
        return lines, "سرویس تو روی سرور پیدا نشد.", "دکمه‌ی گزارش را بزن تا پشتیبانی درستش کند.", "missing"
    if f["online"]:
        return (lines, "طبق سرور همین الان متصل هستی. پس مشکل از اتصال نیست؛ احتمالاً سایت یا برنامه‌ی خاصی باز نمی‌شود.",
                "کانفیگ دیگری انتخاب کن، برنامه را یک بار ببند و باز کن، و اگر فقط یک سایت باز نمی‌شود DNS برنامه را روی 1.1.1.1 بگذار.",
                "online")
    tip = ("۱) در برنامه، اشتراک را به‌روز (Update) کن.\n۲) یک کانفیگ دیگر را انتخاب کن.\n"
           "۳) حالت پرواز را روشن و خاموش کن، یا اینترنت دیگری (وای‌فای/دیتا) را امتحان کن.\n۴) تاریخ و ساعت گوشی را خودکار بگذار.")
    if f["server_ok"] is None:
        return lines, "نتوانستیم سرور را کامل بررسی کنیم.", tip, "unknown"
    return lines, "سرویس و سرور سالم‌اند. مشکل به احتمال زیاد از برنامه یا اینترنت گوشی است.", tip, "client"


def report(name: str, facts: dict, now: float = None) -> tuple:
    """(متن HTML صفحه، کد مشکل، خلاصه‌ی متنی برای تیکت)."""
    lines, verdict, tip, code = evaluate(facts, now)
    checks = "\n".join(lines)
    text = (f"🩺 <b>عیب‌یابی اتصال</b>\n➖➖➖➖➖➖➖➖\n#️⃣ سرویس: <code>{html.escape(str(name))}</code>\n\n"
            f"{checks}\n\n🔎 <b>نتیجه:</b> {verdict}\n\n<blockquote>{tip}</blockquote>")
    return text, code, f"{checks}\nنتیجه: {verdict}"
