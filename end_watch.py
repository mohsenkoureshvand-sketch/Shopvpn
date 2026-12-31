# -*- coding: utf-8 -*-
"""پایان اشتراک: پیام به کاربر وقتی حجم یا زمان تمام شد و حذف بعد از مهلت (پیش‌فرض ۳ روز).

فقط وقتی پنل صریحاً وضعیت را تأیید کند عمل می‌کند؛ با خطای اتصال هیچ کاری انجام نمی‌شود.
سرویس تمدیدشده از فهرست پایان‌یافته‌ها بیرون می‌آید.
"""
import asyncio
import html
import logging
from datetime import datetime, timedelta, timezone

log = logging.getLogger("end_watch")

TEXT_KEY, DAYS_KEY = "end_watch_text", "end_delete_days"
DEFAULT_DAYS = 3
DEFAULT_TEXT = ("⛔️ اشتراک شما تمام شد.\n\n📦 سرویس: <b>{name}</b>\n📌 دلیل: {reason}\n\n"
                "اگر قصد ادامه دارید، لطفاً برای تمدید اقدام کنید.\n"
                "در صورت تمدید نشدن، سرویس بعد از {days} روز حذف می‌شود.")
VARIABLES = {"{name}": "نام سرویس", "{reason}": "تمام شدن حجم یا زمان", "{days}": "مهلت حذف (روز)"}


def init(db) -> None:
    with db._get_conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS end_watch (custom_id INTEGER PRIMARY KEY, "
                  "ended_at TEXT, notified INTEGER DEFAULT 0)")


def delete_days(db) -> int:
    """۰ یعنی حذف خودکار خاموش."""
    try:
        return max(0, int(db.get_setting(DAYS_KEY, str(DEFAULT_DAYS))))
    except (TypeError, ValueError):
        return DEFAULT_DAYS


def ended_ids(db) -> set:
    init(db)
    with db._get_conn() as c:
        return {r[0] for r in c.execute("SELECT custom_id FROM end_watch")}


def legend(db) -> str:
    days = delete_days(db)
    tail = f"\n(سرویس قرمزِ تمدیدنشده بعد از {days} روز پاک می‌شود)" if days else ""
    return "🟢 سبز: فعال و قابل استفاده\n🔴 قرمز: تمام‌شده یا غیرفعال" + tail


def _get(row, key, default=None):
    return row[key] if key in row.keys() else default


def _db_expiry(row):
    try:
        value = datetime.fromisoformat(str(_get(row, "expires_at") or ""))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def is_active(row, ended: set) -> bool:
    """رنگ سرویس در فهرست."""
    if str(_get(row, "status") or "active") != "active" or _get(row, "enabled", 1) == 0:
        return False
    if row["id"] in ended:
        return False
    expiry = _db_expiry(row)
    return not (expiry and expiry <= datetime.now(timezone.utc))


def end_reason(usage: dict, db_expiry, now) -> str:
    """دلیل پایان یا رشته‌ی خالی."""
    used, limit = usage.get("used_bytes") or 0, usage.get("data_limit_bytes") or 0
    expiry = usage.get("expires_at")
    expiry = datetime.fromtimestamp(float(expiry), tz=timezone.utc) if expiry else db_expiry
    status = str(usage.get("status") or "").lower()
    if status == "limited" or (limit > 0 and used >= limit):
        return "تمام شدن حجم"
    if status == "expired" or (expiry and expiry <= now):
        return "تمام شدن زمان"
    return ""


def message_text(db, name: str, reason: str) -> str:
    values = {"{name}": html.escape(name), "{reason}": reason, "{days}": str(delete_days(db) or DEFAULT_DAYS)}
    text = db.get_setting(TEXT_KEY, "") or DEFAULT_TEXT
    for key, value in values.items():
        text = text.replace(key, value)
    return text


def _candidates(db) -> list:
    with db._get_conn() as c:
        rows = c.execute("SELECT * FROM custom_configs WHERE status='active'").fetchall()
        try:  # سرویس‌های «پرداخت به‌ازای مصرف» حجم و مدت ثابت ندارند
            payg = {str(r[0]).split(":")[-1] for r in c.execute(
                "SELECT service_id FROM payg_provisioned_services WHERE service_kind='vpn'")}
        except Exception:
            payg = set()
    return [r for r in rows if str(r["id"]) not in payg]


async def _usage(db, row):
    """وضعیت سرویس روی پنل؛ None یعنی معلوم نیست."""
    from panel_providers import get_provider
    server = await asyncio.to_thread(db.get_panel_server, _get(row, "panel_server_id") or 0)
    if not server or not server["is_active"]:
        return None
    try:
        return await asyncio.wait_for(get_provider(server).get_user_usage(row["username"]), 25)
    except Exception as exc:
        # پنلی که خودش کاربر منقضی را پاک کرده است
        expiry = _db_expiry(row)
        low = str(exc).lower()
        if expiry and expiry <= datetime.now(timezone.utc) and any(m in low for m in ("404", "not found", "پیدا نشد")):
            return {"status": "expired"}
        return None


async def _notify(bot, db, row, reason: str) -> None:
    from notification_i18n import send_telegram
    from renewal_reminders import _renew_markup
    markup, _label = await _renew_markup(db, "custom", row["id"], row["user_id"])
    name = _get(row, "display_name") or row["username"]
    await send_telegram(bot, db, row["user_id"], message_text(db, name, reason),
                        reply_markup=markup, parse_mode="HTML")


async def _delete(db, row) -> bool:
    from cleanup_loop import _provider_action
    ok, why = await _provider_action(db, row, "delete")
    if not ok:
        log.warning("حذف سرویس #%s ناموفق بود: %s", row["id"], why)
        return False
    now = datetime.utcnow().isoformat()
    if not await asyncio.to_thread(db.mark_cleanup_deleted, row["id"], now):
        return False
    await asyncio.to_thread(db.add_custom_config_history, row["id"], "cleanup_delete",
                            "حذف خودکار پس از پایان اشتراک و تمدید نشدن")
    return True


async def run_once(bot, db, now=None) -> dict:
    init(db)
    now = now or datetime.now(timezone.utc)
    result = {"notified": 0, "deleted": 0}
    for row in await asyncio.to_thread(_candidates, db):
        try:
            usage = await _usage(db, row)
            if usage is None:
                continue
            reason = end_reason(usage, _db_expiry(row), now)
            with db._get_conn() as c:
                if not reason:  # فعال یا تمدیدشده
                    c.execute("DELETE FROM end_watch WHERE custom_id=?", (row["id"],))
                    continue
                c.execute("INSERT OR IGNORE INTO end_watch (custom_id, ended_at) VALUES (?, ?)",
                          (row["id"], now.isoformat()))
                seen = c.execute("SELECT ended_at, notified FROM end_watch WHERE custom_id=?",
                                 (row["id"],)).fetchone()
            if not seen[1]:
                with db._get_conn() as c:  # یک بار، حتی اگر کاربر ربات را بسته باشد
                    c.execute("UPDATE end_watch SET notified=1 WHERE custom_id=?", (row["id"],))
                await _notify(bot, db, row, reason)
                result["notified"] += 1
                continue
            days = delete_days(db)
            if (days and not _get(row, "auto_renew", 0)
                    and now >= datetime.fromisoformat(seen[0]) + timedelta(days=days)
                    and await _delete(db, row)):
                with db._get_conn() as c:
                    c.execute("DELETE FROM end_watch WHERE custom_id=?", (row["id"],))
                result["deleted"] += 1
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("بررسی پایان سرویس #%s ناموفق بود.", row["id"], exc_info=True)
    return result
