# -*- coding: utf-8 -*-
"""دستورهای مالک: /firstbuy (تخفیف خرید اول) و /desc (توضیحات پلن‌ها)."""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import first_buy

CHOICES = (10, 20, 30, 40, 50, 60, 70, 80)


def _btn(text, data, style=None):
    return InlineKeyboardButton(text=text, callback_data=data, style=style)


def _products(db) -> list:
    return [p for c in db.get_categories(active_only=True) for p in db.get_products(c["id"], active_only=True)]


def _main(db):
    text = ("🎁 تخفیف خرید اول\n\nروی هر پلن بزنید و درصدش را انتخاب کنید. "
            "پلن‌های سبز تخفیف دارند.\n\nمتن هدیه:\n" + (db.get_setting(first_buy.TEXT_KEY, "") or first_buy.DEFAULT_TEXT))
    rows = []
    for p in _products(db)[:90]:
        pct = first_buy.plan_percent(db, p["id"])
        label = f"🎁 {pct}٪ — {p['name']}" if pct else p["name"]
        rows.append([_btn(label, f"fbd:p:{p['id']}", "success" if pct else None)])
    rows.append([_btn("همه پلن‌ها", "fbd:p:0", "primary"), _btn("✏️ تغییر متن", "fbd:text", "primary")])
    rows.append([_btn("خاموش کردن همه", "fbd:set:0:0", "danger")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _picker(db, pid: int):
    product = db.get_product(pid) if pid else None
    name = product["name"] if product else "همه پلن‌ها"
    text = (f"«{name}»\nدرصد تخفیف خرید اول را انتخاب کنید.\n"
            f"عدد دیگر (۱ تا ۹۰): /firstbuy {pid} 15")
    buttons = [_btn(f"{c}٪", f"fbd:set:{pid}:{c}") for c in CHOICES]
    return text, InlineKeyboardMarkup(inline_keyboard=[
        buttons[:4], buttons[4:], [_btn("بدون تخفیف", f"fbd:set:{pid}:0", "danger")], [_btn("⬅️ بازگشت", "fbd:main")]])


def _save(db, pid: int, value: int) -> None:
    if pid:
        first_buy.set_plan(db, pid, value)
    else:
        first_buy.set_percent(db, value)


# متن آماده؛ حجم و مدت جداگانه زیر توضیحات نمایش داده می‌شوند
READY_DESC = ("🚀 سرعت بالا و اتصال پایدار\n"
              "📱 مناسب گوشی و کامپیوتر\n"
              "⚡️ تحویل فوری پس از تأیید پرداخت\n"
              "🛟 پشتیبانی تا پایان اشتراک")


def _desc_list(db):
    rows = [[_btn(p["name"], f"pds:p:{p['id']}")] for p in _products(db)[:90]]
    rows.append([_btn("یک متن برای همه پلن‌ها", "pds:p:0", "primary")])
    return "📝 توضیحات پلن‌ها\n\nپلنی را که می‌خواهید ویرایش کنید انتخاب کنید.", InlineKeyboardMarkup(inline_keyboard=rows)


def _desc_view(db, pid: int):
    product = db.get_product(pid) if pid else None
    if product:
        text = f"«{product['name']}»\n\nتوضیح فعلی:\n{product['description'] or '---'}"
    else:
        text = "همه پلن‌ها\n\nمتن تازه جای توضیح همه‌ی پلن‌ها را می‌گیرد."
    text += "\n\nمتن تازه را همین‌جا بفرستید (می‌تواند چند خط باشد)، یا متن آماده را ببینید."
    return text, InlineKeyboardMarkup(inline_keyboard=[
        [_btn("✨ متن آماده", f"pds:ready:{pid}", "primary")],
        [_btn("پاک کردن توضیح", f"pds:clear:{pid}", "danger")],
        [_btn("⬅️ بازگشت", "pds:list")]])


def _preview(pid: int, text: str):
    return ("پیش‌نمایش:\n\n" + (text or "(بدون توضیح)"), InlineKeyboardMarkup(inline_keyboard=[
        [_btn("✅ ذخیره", "pds:save", "success")],
        [_btn("انصراف", f"pds:p:{pid}")]]))


def create_router(db, owner_id: int) -> Router:
    router = Router()
    waiting = {}  # نوشتن متن: {owner: ("gift", None) یا ("desc", pid)}
    draft = {}    # توضیح در انتظار تأیید: {owner: (pid, text)}

    async def show(call: CallbackQuery, view, note=None):
        try:
            await call.message.edit_text(view[0], reply_markup=view[1], parse_mode=None)
        except Exception:
            pass
        await call.answer(note)

    @router.message(Command("firstbuy"), F.from_user.id == owner_id)
    async def cmd(message: Message):
        waiting.pop(owner_id, None)
        parts = (message.text or "").split()
        if len(parts) == 3:
            try:
                _save(db, int(parts[1]), int(parts[2].strip("%٪")))
            except ValueError:
                pass
        text, markup = _main(db)
        await message.answer(text, reply_markup=markup, parse_mode=None)

    @router.callback_query(F.data.startswith("fbd:"), F.from_user.id == owner_id)
    async def press(call: CallbackQuery):
        parts = call.data.split(":")
        waiting.pop(owner_id, None)
        if parts[1] == "p":
            return await show(call, _picker(db, int(parts[2])))
        if parts[1] == "set":
            _save(db, int(parts[2]), int(parts[3]))
        if parts[1] == "reset":
            db.set_setting(first_buy.TEXT_KEY, "")
        if parts[1] == "text":
            waiting[owner_id] = ("gift", None)
            return await show(call, (
                "متن تازه را همین‌جا بفرستید.\nهر جا {percent} بنویسید، بیشترین درصد تخفیف می‌نشیند.",
                InlineKeyboardMarkup(inline_keyboard=[[_btn("متن پیش‌فرض", "fbd:reset")], [_btn("انصراف", "fbd:main")]]),
            ))
        await show(call, _main(db))

    @router.message(Command("desc"), F.from_user.id == owner_id)
    async def desc_cmd(message: Message):
        waiting.pop(owner_id, None)
        text, markup = _desc_list(db)
        await message.answer(text, reply_markup=markup, parse_mode=None)

    @router.callback_query(F.data.startswith("pds:"), F.from_user.id == owner_id)
    async def desc_press(call: CallbackQuery):
        parts = call.data.split(":")
        action = parts[1]
        waiting.pop(owner_id, None)
        if action == "p":
            pid = int(parts[2])
            waiting[owner_id] = ("desc", pid)
            return await show(call, _desc_view(db, pid))
        if action in ("ready", "clear"):
            pid = int(parts[2])
            draft[owner_id] = (pid, READY_DESC if action == "ready" else "")
            return await show(call, _preview(*draft[owner_id]))
        if action == "save":
            if owner_id not in draft:
                return await call.answer("دوباره /desc را بزنید", show_alert=True)
            pid, value = draft.pop(owner_id)
            for p in ([db.get_product(pid)] if pid else _products(db)):
                db.edit_product(p["id"], description=value)
            return await show(call, _desc_list(db), "✅ ذخیره شد")
        await show(call, _desc_list(db))

    @router.message(F.from_user.id == owner_id, F.text, ~F.text.startswith("/"), lambda _: owner_id in waiting)
    async def new_text(message: Message):
        kind, pid = waiting.pop(owner_id)
        if kind == "desc":
            draft[owner_id] = (pid, message.text.strip()[:900])
            text, markup = _preview(*draft[owner_id])
            return await message.answer(text, reply_markup=markup, parse_mode=None)
        db.set_setting(first_buy.TEXT_KEY, message.text.strip()[:700])
        text, markup = _main(db)
        await message.answer("✅ ذخیره شد\n\n" + text, reply_markup=markup, parse_mode=None)

    return router
