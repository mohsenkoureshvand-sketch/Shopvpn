# -*- coding: utf-8 -*-
"""دستور /endtext: متن پیام پایان اشتراک و مهلت حذف."""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import end_watch


def create_router(db, owner_id) -> Router:
    router = Router(name="end_watch")
    state = {"waiting": False}

    def is_owner(event):
        return bool(event.from_user) and event.from_user.id == int(owner_id)

    def kb():
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✏️ تغییر متن", callback_data="adm_end:edit")],
            [InlineKeyboardButton(text="♻️ متن پیش‌فرض", callback_data="adm_end:reset")]])

    async def show(message: Message):
        days = end_watch.delete_days(db)
        variables = "\n".join(f"{k}  {v}" for k, v in end_watch.VARIABLES.items())
        await message.answer(f"پیام پایان اشتراک. متغیرها:\n{variables}\n\n"
                             f"مهلت حذف: {days or 'خاموش'} روز\nتغییر مهلت: /endtext 5 (عدد ۰ یعنی حذف نشود)",
                             parse_mode=None)
        await message.answer(db.get_setting(end_watch.TEXT_KEY, "") or end_watch.DEFAULT_TEXT,
                             parse_mode="HTML", reply_markup=kb())

    @router.message(Command("endtext"), is_owner)
    async def command(message: Message):
        state["waiting"] = False
        parts = (message.text or "").split()
        if len(parts) > 1 and parts[1].isdigit():
            db.set_setting(end_watch.DAYS_KEY, str(int(parts[1])))
        await show(message)

    @router.callback_query(F.data.startswith("adm_end:"), is_owner)
    async def buttons(call: CallbackQuery):
        await call.answer()
        if call.data.endswith("edit"):
            state["waiting"] = True
            await call.message.answer("متن تازه را بفرستید. برای لغو: /endtext", parse_mode=None)
        else:
            db.set_setting(end_watch.TEXT_KEY, "")
            await show(call.message)

    @router.message(lambda m: state["waiting"] and is_owner(m) and m.chat.type == "private"
                    and m.text and not m.text.startswith("/"))
    async def receive(message: Message):
        state["waiting"] = False
        db.set_setting(end_watch.TEXT_KEY, message.html_text)
        await message.answer("ذخیره شد ✅", parse_mode=None)
        await show(message)

    return router
