# -*- coding: utf-8 -*-
"""دکمه‌ی «⬅️ مرحله قبل» کنار «انصراف».

هر صفحه‌ای که ربات نشان می‌دهد همراه وضعیت کاربر (FSM) در حافظه نگه داشته می‌شود؛
با زدن دکمه، صفحه و وضعیت قبلی برمی‌گردند و سفارش پرداخت‌نشده‌ی بعد از آن لغو می‌شود.
"""
import asyncio
import logging
from collections import deque
from contextvars import ContextVar

from aiogram import BaseMiddleware, F, Router
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton

log = logging.getLogger("step_back")

DATA = "step_back"
BACK_TEXT = "⬅️ مرحله قبل"
CANCEL_DATA = {"cancel_flow", "resreq_cancel_payment", "acct:addsvc_cancel", "acct:merge_cancel"}
# دکمه‌هایی که همان صفحه را دوباره می‌کشند، مرحله‌ی تازه حساب نمی‌شوند
SAME_SCREEN = ("qty_inc", "qty_dec", "noop", "pay_change")
LIMIT = 12

_current = ContextVar("step_back_update", default=None)  # {"chat": id, "screen": {...}}


class History:
    def __init__(self):
        self.chats = {}

    def push(self, chat_id: int, entry: dict, replace_top: bool = False) -> None:
        items = self.chats.setdefault(chat_id, deque(maxlen=LIMIT))
        if items and replace_top and items[-1]["message_id"] == entry["message_id"]:
            items[-1] = entry
        else:
            items.append(entry)

    def previous(self, chat_id: int, message_id: int):
        """صفحه‌ی قبل از صفحه‌ای که دکمه‌اش زده شد؛ صفحه‌های بعد از آن دور ریخته می‌شوند."""
        items = self.chats.get(chat_id)
        if not items:
            return None
        here = next((i for i in range(len(items) - 1, -1, -1) if items[i]["message_id"] == message_id), None)
        if here is None:  # صفحه‌ی فعلی ثبت نشده (مثلاً پیام غنی)
            return items[-1]
        if here == 0:
            return None
        while len(items) > here:
            items.pop()
        return items[-1]


def _with_back(markup):
    rows = getattr(markup, "inline_keyboard", None)
    if not rows or any(b.callback_data == DATA for row in rows for b in row):
        return None
    out, added = [], False
    for row in rows:
        if not added and any(b.callback_data in CANCEL_DATA for b in row):
            row = [InlineKeyboardButton(text=BACK_TEXT, callback_data=DATA), *row]
            added = True
        out.append(row)
    return markup.model_copy(update={"inline_keyboard": out}) if added else None


class _Recorder(BaseRequestMiddleware):
    def __init__(self, history):
        self.h = history

    async def __call__(self, make_request, bot, method):
        ctx = _current.get()
        chat_id = getattr(method, "chat_id", None)
        if ctx is None or chat_id != ctx["chat"]:
            return await make_request(bot, method)
        original = method
        if self.h.chats.get(chat_id):
            markup = _with_back(getattr(method, "reply_markup", None))
            if markup is not None:
                method = method.model_copy(update={"reply_markup": markup})
        result = await make_request(bot, method)
        text = getattr(original, "text", None)
        message_id = getattr(result, "message_id", None) or getattr(original, "message_id", None)
        if isinstance(text, str) and message_id and getattr(original, "reply_markup", None) is not None \
                and getattr(original.reply_markup, "inline_keyboard", None):
            mode = getattr(original, "parse_mode", None)
            ctx["screen"] = {"message_id": message_id, "text": text, "markup": original.reply_markup,
                             "parse_mode": mode if mode is None or isinstance(mode, str) else False}
        return result


class _Tracker(BaseMiddleware):
    def __init__(self, history):
        self.h = history

    async def __call__(self, handler, event, data):
        message = getattr(event, "message", None) or event
        chat = getattr(message, "chat", None)
        state = data.get("state")
        if chat is None or chat.type != "private" or state is None:
            return await handler(event, data)
        pressed = getattr(event, "data", None) or ""
        if (getattr(event, "text", None) or "").startswith("/start"):
            self.h.chats.pop(chat.id, None)
        ctx = {"chat": chat.id, "screen": None}
        token = _current.set(ctx)
        try:
            return await handler(event, data)
        finally:
            _current.reset(token)
            screen = ctx["screen"]
            if screen and pressed != DATA:
                screen["state"] = await state.get_state()
                screen["data"] = dict(await state.get_data())
                self.h.push(chat.id, screen, replace_top=pressed.startswith(SAME_SCREEN))


def create_router(db, history) -> Router:
    router = Router()

    @router.callback_query(F.data == DATA)
    async def go_back(call: CallbackQuery, state: FSMContext):
        chat_id = call.message.chat.id
        entry = history.previous(chat_id, call.message.message_id)
        if not entry:
            await call.answer("مرحله‌ی قبلی در دسترس نیست؛ «انصراف» را بزنید.", show_alert=True)
            return
        # سفارشی که بعد از آن مرحله ساخته شده لغو می‌شود (کیف پول و کد تخفیف برمی‌گردند)
        order_id = (await state.get_data()).get("order_id")
        if order_id and entry["data"].get("order_id") != order_id:
            order = await asyncio.to_thread(db.get_order, order_id)
            if order and order["user_id"] == call.from_user.id:
                if order["status"] != "pending" or order["receipt_file_id"]:
                    await call.answer("این سفارش ثبت شده و دیگر نمی‌شود به عقب برگشت.", show_alert=True)
                    return
                await asyncio.to_thread(db.reject_order, order_id, "user_cancel")
        await state.set_state(entry["state"])
        await state.set_data(dict(entry["data"]))
        await call.answer()
        # پیام تازه فرستاده می‌شود، چون پیام کارت ممکن است زمان‌بندی حذف خودکار داشته باشد
        try:
            await call.message.delete()
        except Exception:
            log.debug("could not delete the current step", exc_info=True)
        kwargs = {} if entry["parse_mode"] is False else {"parse_mode": entry["parse_mode"]}
        markup = entry["markup"]
        if len(history.chats[chat_id]) > 1:
            markup = _with_back(markup) or markup
        sent = await call.message.answer(entry["text"], reply_markup=markup, **kwargs)
        entry["message_id"] = sent.message_id

    return router


def install(bot, dp, db) -> None:
    history = History()
    tracker = _Tracker(history)
    dp.message.outer_middleware(tracker)
    dp.callback_query.outer_middleware(tracker)
    bot.session.middleware(_Recorder(history))
    dp.include_router(create_router(db, history))
