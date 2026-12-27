# -*- coding: utf-8 -*-
"""دستور /firstbuy برای مالک: تعیین درصد تخفیف خرید اول."""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import first_buy

CHOICES = (0, 10, 20, 30, 50, 80)


def _text(db) -> str:
    pct = first_buy.percent(db)
    state = f"روشن: {pct}٪" if pct else "خاموش"
    return (f"🎁 تخفیف خرید اول — {state}\n\n"
            "یکی از درصدها را بزنید، یا عدد دلخواه (۱ تا ۹۰) را این‌طور بفرستید:\n/firstbuy 15")


def _kb() -> InlineKeyboardMarkup:
    buttons = [InlineKeyboardButton(text="خاموش" if p == 0 else f"{p}٪", callback_data=f"fbd:{p}") for p in CHOICES]
    return InlineKeyboardMarkup(inline_keyboard=[buttons[:3], buttons[3:]])


def create_router(db, owner_id: int) -> Router:
    router = Router()

    @router.message(Command("firstbuy"), F.from_user.id == owner_id)
    async def cmd(message: Message):
        parts = (message.text or "").split()
        if len(parts) > 1:
            try:
                first_buy.set_percent(db, int(parts[1].strip("%٪")))
            except ValueError:
                pass
        await message.answer(_text(db), reply_markup=_kb(), parse_mode=None)

    @router.callback_query(F.data.startswith("fbd:"), F.from_user.id == owner_id)
    async def pick(call: CallbackQuery):
        first_buy.set_percent(db, int(call.data.split(":")[1]))
        await call.answer("ذخیره شد")
        try:
            await call.message.edit_text(_text(db), reply_markup=_kb(), parse_mode=None)
        except Exception:
            pass

    return router
