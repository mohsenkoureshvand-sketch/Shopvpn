# -*- coding: utf-8 -*-
"""استیکر قبل از متن هر بخش. مالک: /sticker (تنظیم) و /stickers (فهرست و حذف)."""
import contextvars
import logging

from aiogram import F, Router
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.filters import Command
from aiogram.methods import EditMessageText, SendAnimation, SendMessage, SendPhoto, SendVideo
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import sticker_rules as rules
from rich_message import SendRichMessage

log = logging.getLogger("stickers")

# استیکرِ در انتظارِ همین آپدیت: {"chat": .., "file": ..} یا None
_pending = contextvars.ContextVar("ui_sticker", default=None)
_SENDS = (SendMessage, SendPhoto, SendVideo, SendAnimation, SendRichMessage)


class StickerSender(BaseRequestMiddleware):
    """درست قبل از اولین پیامِ پاسخ، استیکر را می‌فرستد."""

    async def __call__(self, make_request, bot, method):
        p = _pending.get()
        if (not p or not p.get("file") or str(getattr(method, "chat_id", "")) != str(p["chat"])
                or not isinstance(method, _SENDS + (EditMessageText,))):
            return await make_request(bot, method)
        file_id, p["file"] = p["file"], None  # فقط یک بار
        try:
            await bot.send_sticker(p["chat"], file_id)
        except Exception:
            log.warning("ارسال استیکر ناموفق بود.", exc_info=True)
            return await make_request(bot, method)
        if isinstance(method, EditMessageText):
            # ویرایش پیام قبلی، متن را بالای استیکر می‌گذاشت؛ پس پیام را از نو می‌فرستیم
            new = SendMessage(chat_id=method.chat_id, text=method.text, parse_mode=method.parse_mode,
                              entities=method.entities, reply_markup=method.reply_markup,
                              link_preview_options=method.link_preview_options)
            result = await bot(new)
            try:
                await bot.delete_message(method.chat_id, method.message_id)
            except Exception:
                pass
            return result
        return await make_request(bot, method)


async def send_delivery(bot, db, chat_id: int, is_test: bool) -> None:
    """استیکر قبل از پیام تحویل کانفیگ."""
    if db is None:
        return
    try:
        file_id = rules.find(db, "delivery:test" if is_test else "delivery:sale")
        if file_id:
            if _pending.get():
                _pending.get()["file"] = None  # دو استیکر پشت سر هم نیاید
            await bot.send_sticker(chat_id, file_id)
    except Exception:
        log.warning("ارسال استیکر تحویل ناموفق بود.", exc_info=True)


def _kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in r] for r in rows])


def install(bot, dp, db, owner_id) -> None:
    rules.init(db)
    owner = int(owner_id)
    state = {"waiting": False, "file": None, "last": None}
    router = Router(name="stickers")

    def is_owner(event):
        return bool(event.from_user) and event.from_user.id == owner

    async def record(bot_, chat_id, key, title):
        file_id, state["file"] = state["file"], None
        shared = rules.pattern(key)
        rules.save(db, shared, file_id, title)
        state["last"] = (key, shared, file_id, title)
        markup = _kb([[("🎯 فقط همین یک دکمه", "stk:one")]]) if shared != key else None
        note = " (برای همه‌ی دکمه‌های مشابه، مثلاً همه‌ی پلن‌ها)" if shared != key else ""
        await bot_.send_message(chat_id, f"✅ استیکر برای «{title}» ذخیره شد{note}.", reply_markup=markup, parse_mode=None)

    async def trigger(handler, event, data):
        """outer middleware برای پیام و دکمه."""
        is_call = isinstance(event, CallbackQuery)
        message = event.message if is_call else event
        if message is None or message.chat.type != "private":
            return await handler(event, data)
        if is_call:
            key = rules.callback_key(event.data)
            buttons = [b for r in getattr(message.reply_markup, "inline_keyboard", None) or [] for b in r]
            title = next((b.text for b in buttons if b.callback_data == event.data), event.data)
        else:
            key = rules.message_key(event.text)
            title = key[4:]
        if not key or key.startswith(("cb:stk:", "cb:uie:", "cb:uic:", "txt:/sticker", "txt:/ui")):
            return await handler(event, data)
        if state["waiting"] and is_owner(event) and state["file"]:
            state["waiting"] = False
            await record(data["bot"], message.chat.id, key, title)
        file_id = rules.find(db, key)
        token = _pending.set({"chat": message.chat.id, "file": file_id} if file_id else None)
        try:
            return await handler(event, data)
        finally:
            _pending.reset(token)

    @router.message(Command("sticker"), is_owner)
    async def start(message: Message):
        state.update(waiting=True, file=None)
        await message.answer("استیکر را بفرستید.", parse_mode=None)

    @router.message(F.sticker, is_owner, lambda m: state["waiting"] and not state["file"])
    async def got_sticker(message: Message):
        state["file"] = message.sticker.file_id
        await message.answer(
            "حالا دکمه‌ای را بزنید که می‌خواهید استیکر قبل از متن آن بیاید.\nیا یکی از این دو را انتخاب کنید:",
            reply_markup=_kb([[(t, f"stk:set:{k}")] for k, t in rules.DELIVERY.items()] + [[("❌ انصراف", "stk:cancel")]]),
            parse_mode=None)

    def listing():
        rows = [[(f"🗑 {title or key}"[:60], f"stk:del:{i}")] for i, (key, _f, title) in enumerate(rules.all_rows(db))]
        return _kb(rows) if rows else None

    @router.message(Command("stickers"), is_owner)
    async def show(message: Message):
        markup = listing()
        await message.answer("برای حذف بزنید:" if markup else "هنوز استیکری تنظیم نشده. /sticker", reply_markup=markup, parse_mode=None)

    @router.callback_query(F.data.startswith("stk:"), is_owner)
    async def buttons(call: CallbackQuery):
        _, action, *rest = call.data.split(":", 2)
        if action == "set" and state["file"]:
            state["waiting"] = False
            await record(call.bot, call.message.chat.id, rest[0], rules.DELIVERY[rest[0]])
        elif action == "cancel":
            state.update(waiting=False, file=None)
            await call.message.edit_text("لغو شد.", parse_mode=None)
        elif action == "one" and state["last"]:
            key, shared, file_id, title = state["last"]
            rules.delete(db, shared)
            rules.save(db, key, file_id, title)
            state["last"] = None
            await call.message.edit_text(f"✅ فقط برای «{title}».", parse_mode=None)
        elif action == "del":
            rows = rules.all_rows(db)
            index = int(rest[0])
            if index < len(rows):
                rules.delete(db, rows[index][0])
            await call.message.edit_reply_markup(reply_markup=listing())
        await call.answer()

    dp.message.outer_middleware(trigger)
    dp.callback_query.outer_middleware(trigger)
    bot.session.middleware(StickerSender())
    dp.include_router(router)
