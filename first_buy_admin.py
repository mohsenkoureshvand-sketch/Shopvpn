# -*- coding: utf-8 -*-
"""دستور /firstbuy برای مالک: انتخاب پلن‌ها، درصد هر کدام و متن هدیه."""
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


def create_router(db, owner_id: int) -> Router:
    router = Router()
    waiting = set()  # مالک در حال نوشتن متن هدیه

    async def show(call: CallbackQuery, view):
        try:
            await call.message.edit_text(view[0], reply_markup=view[1], parse_mode=None)
        except Exception:
            pass
        await call.answer()

    @router.message(Command("firstbuy"), F.from_user.id == owner_id)
    async def cmd(message: Message):
        waiting.discard(owner_id)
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
        waiting.discard(owner_id)
        if parts[1] == "p":
            return await show(call, _picker(db, int(parts[2])))
        if parts[1] == "set":
            _save(db, int(parts[2]), int(parts[3]))
        if parts[1] == "reset":
            db.set_setting(first_buy.TEXT_KEY, "")
        if parts[1] == "text":
            waiting.add(owner_id)
            return await show(call, (
                "متن تازه را همین‌جا بفرستید.\nهر جا {percent} بنویسید، بیشترین درصد تخفیف می‌نشیند.",
                InlineKeyboardMarkup(inline_keyboard=[[_btn("متن پیش‌فرض", "fbd:reset")], [_btn("انصراف", "fbd:main")]]),
            ))
        await show(call, _main(db))

    @router.message(F.from_user.id == owner_id, F.text, ~F.text.startswith("/"), lambda _: owner_id in waiting)
    async def new_text(message: Message):
        waiting.discard(owner_id)
        db.set_setting(first_buy.TEXT_KEY, message.text.strip()[:700])
        text, markup = _main(db)
        await message.answer("✅ ذخیره شد\n\n" + text, reply_markup=markup, parse_mode=None)

    return router
