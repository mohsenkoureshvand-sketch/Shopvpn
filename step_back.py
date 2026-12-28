# -*- coding: utf-8 -*-
"""دکمه‌ی «⬅️ مرحله قبل» کنار «انصراف».

هر صفحه‌ای که ربات نشان می‌دهد همراه وضعیت کاربر (FSM) در حافظه نگه داشته می‌شود؛
با زدن دکمه، صفحه و وضعیت قبلی برمی‌گردند و سفارش پرداخت‌نشده‌ی بعد از آن لغو می‌شود.
در مسیر خرید فقط مرحله‌ی فعلی در گفتگو می‌ماند: صفحه‌ی قبلی و متن تایپ‌شده‌ی کاربر پاک می‌شوند.
پیام تحویل اشتراک، منوها و رسیدها هیچ‌وقت پاک نمی‌شوند.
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
# فقط متنی که در این وضعیت‌ها تایپ شده پاک می‌شود (نه پیام پشتیبانی یا گفتگو با دستیار)
INPUT_STATES = ("BuyFlow:", "DiscountEntry:", "RenewalDiscountEntry:", "CustomConfigFlow:", "RenewalFlow:", "WalletTopup:")
# صفحه‌ای که یکی از این دکمه‌ها را دارد «مرحله‌ی فرایند» است و با رفتن به مرحله‌ی بعد پاک می‌شود
FLOW = ("cat:", "prod:", "back_categories", "buy_start:", "buy_users", "enter_code:", "qty_", "wallet_choice",
        "custom_config_random_username", "pay_", "receipt_go", "check_", "xgw_check:", "renew_", "ccf_",
        "cancel_flow", "resreq_cancel_payment", DATA)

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


def _is_flow(markup) -> bool:
    return any(str(b.callback_data or "").startswith(FLOW)
               for row in (getattr(markup, "inline_keyboard", None) or []) for b in row)


def plan_cleanup(tracked: set, new: list, edited: list, cleared: list, extras: list, pressed: str):
    """(پیام‌هایی که باید پاک شوند، پیام‌های مرحله‌ی فعلی).

    new/edited: لیست (شناسه، دکمه‌ی برگشت دارد؟) از صفحه‌های فرایندِ فرستاده/ویرایش‌شده در این قدم.
    cleared: پیام‌هایی که دکمه‌هایشان برداشته شده (نتیجه‌ی نهایی) و دیگر پاک نمی‌شوند.
    """
    tracked = set(tracked) - set(cleared)
    new_ids, edit_ids = {i for i, _ in new}, {i for i, _ in edited} - set(cleared)
    if not new_ids and not edit_ids:
        return set(), tracked
    if pressed.startswith("receipt_go"):  # شماره کارت باید جلوی چشم کاربر بماند
        return set(), tracked | new_ids
    if new_ids:
        keep = new_ids | set(extras)
        if not all(back for _, back in new):  # مثل لینک درگاه: فاکتور بالایش بماند
            keep |= edit_ids
    else:
        keep = edit_ids
    return (tracked | edit_ids) - keep, keep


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
        self._note(ctx, original, method, result)
        text = getattr(original, "text", None)
        message_id = getattr(result, "message_id", None) or getattr(original, "message_id", None)
        if isinstance(text, str) and message_id and getattr(original, "reply_markup", None) is not None \
                and getattr(original.reply_markup, "inline_keyboard", None):
            mode = getattr(original, "parse_mode", None)
            ctx["screen"] = {"message_id": message_id, "text": text, "markup": original.reply_markup,
                             "parse_mode": mode if mode is None or isinstance(mode, str) else False}
        return result


    @staticmethod
    def _note(ctx, original, sent, result):
        edit_id = getattr(original, "message_id", None)
        new_id = getattr(result, "message_id", None)
        markup = getattr(sent, "reply_markup", None)
        back = any(b.callback_data == DATA for row in (getattr(markup, "inline_keyboard", None) or []) for b in row)
        is_edit = type(original).__name__.startswith("Edit") or edit_id is not None
        if is_edit:
            if not type(original).__name__.startswith("Delete") and edit_id and new_id:
                if _is_flow(markup):
                    ctx["edited"].append((edit_id, back))
                else:
                    ctx["cleared"].append(edit_id)
        elif new_id:
            if _is_flow(markup):
                ctx["new"].append((new_id, back))
                ctx["opened"].append(any(str(b.callback_data or "").startswith("cat:")
                                         for row in markup.inline_keyboard for b in row))
            elif markup is None and getattr(original, "photo", None) is not None and "pay_card" in ctx["pressed"]:
                ctx["extras"].append(new_id)  # عکس کارت


class _Tracker(BaseMiddleware):
    def __init__(self, history):
        self.h = history
        self.tracked = {}  # chat_id -> شناسه‌ی پیام‌های مرحله‌ی فعلی

    async def _cleanup(self, ctx, chat_id: int, event, bot):
        delete, keep = plan_cleanup(self.tracked.get(chat_id, set()), ctx["new"], ctx["edited"],
                                    ctx["cleared"], ctx["extras"], ctx["pressed"])
        self.tracked[chat_id] = keep
        # متنی که کاربر در این مرحله فرستاده (نام، کد تخفیف، دکمه‌ی منو)؛ رسید و دستورها پاک نمی‌شوند
        text = getattr(event, "text", None)
        opened_shop = any(ctx["opened"])  # دکمه‌ی منوی خرید
        typed = str(ctx["raw_state"] or "").startswith(INPUT_STATES) or opened_shop
        if ctx["new"] and text and typed and not text.startswith("/"):
            delete = delete | {event.message_id}
        for message_id in delete:
            try:
                await bot.delete_message(chat_id, message_id)
            except Exception:  # قدیمی‌تر از ۴۸ ساعت یا از قبل پاک شده
                log.debug("could not delete message %s", message_id, exc_info=True)

    async def __call__(self, handler, event, data):
        message = getattr(event, "message", None) or event
        chat = getattr(message, "chat", None)
        state = data.get("state")
        if chat is None or chat.type != "private" or state is None:
            return await handler(event, data)
        pressed = getattr(event, "data", None) or ""
        if (getattr(event, "text", None) or "").startswith("/start"):
            self.h.chats.pop(chat.id, None)
        ctx = {"chat": chat.id, "screen": None, "pressed": pressed,
               "new": [], "edited": [], "cleared": [], "extras": [], "opened": [],
               "raw_state": data.get("raw_state")}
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
            await self._cleanup(ctx, chat.id, event, data.get("bot"))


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
