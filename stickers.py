# -*- coding: utf-8 -*-
"""استیکر و متن دلخواه هر بخش. مالک: /sticker و /stickers، /text و /texts."""
import contextvars
import logging

from aiogram import F, Router
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.filters import Command
from aiogram.methods import EditMessageText, SendAnimation, SendMessage, SendPhoto, SendVideo
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import sticker_rules as rules
import text_rules
from rich_message import SendRichMessage

log = logging.getLogger("stickers")

# استیکرِ در انتظارِ همین آپدیت: {"chat": .., "file": ..} یا None
_pending = contextvars.ContextVar("ui_sticker", default=None)
_SENDS = (SendMessage, SendPhoto, SendVideo, SendAnimation, SendRichMessage)


async def _custom_text(bot, method, p):
    """نسخه‌ی پیام با متن دلخواه مالک."""
    me = await bot.me()
    variables = text_rules.values(p["db"], p["user"], p["name"], me.username)
    if isinstance(method, SendRichMessage):
        new = text_rules.compose_rich(p["text"], variables, method.rich_message.get("html", ""))
        return method.model_copy(update={"rich_message": {**method.rich_message, "html": new}})
    is_text = isinstance(method, (SendMessage, EditMessageText))
    original = method.text if is_text else getattr(method, "caption", None)
    mode = getattr(method, "parse_mode", None)
    if not isinstance(mode, (str, type(None))):  # پیش‌فرضِ خود بات
        mode = bot.default.parse_mode
    if str(mode).upper().startswith("MARKDOWN"):  # ترکیب با Markdown متن را خراب می‌کند
        return method
    new = text_rules.compose(p["text"], variables, original, str(mode).upper() == "HTML")
    if is_text:
        return method.model_copy(update={"text": new, "parse_mode": "HTML", "entities": None})
    return method.model_copy(update={"caption": new, "parse_mode": "HTML", "caption_entities": None})


class StickerSender(BaseRequestMiddleware):
    """روی اولین پیامِ پاسخ: متن دلخواه را می‌گذارد و قبلش استیکر می‌فرستد."""

    async def __call__(self, make_request, bot, method):
        p = _pending.get()
        if (not p or p.get("done") or str(getattr(method, "chat_id", "")) != str(p["chat"])
                or not isinstance(method, _SENDS + (EditMessageText,))):
            return await make_request(bot, method)
        p["done"] = True  # فقط یک بار (ارسال‌های داخلی خودمان هم دوباره پردازش نمی‌شوند)
        original_method = method
        if p.get("text"):
            try:
                method = await _custom_text(bot, method, p)
            except Exception:
                log.warning("ساخت متن دلخواه ناموفق بود.", exc_info=True)
        if p.get("file"):
            try:
                await bot.send_sticker(p["chat"], p["file"])
            except Exception:
                log.warning("ارسال استیکر ناموفق بود.", exc_info=True)
            else:
                if isinstance(method, EditMessageText):
                    # ویرایش پیام قبلی، متن را بالای استیکر می‌گذاشت؛ پس پیام را از نو می‌فرستیم
                    new = SendMessage(chat_id=method.chat_id, text=method.text, parse_mode=method.parse_mode,
                                      entities=method.entities, reply_markup=method.reply_markup,
                                      link_preview_options=method.link_preview_options)
                    old_id = method.message_id
                    result = await self._send(make_request, bot, new, original_method)
                    try:
                        await bot.delete_message(p["chat"], old_id)
                    except Exception:
                        pass
                    return result
        return await self._send(make_request, bot, method, original_method)

    @staticmethod
    async def _send(make_request, bot, method, original):
        try:
            return await make_request(bot, method)
        except Exception:
            if method is original:
                raise
            log.warning("متن دلخواه پذیرفته نشد؛ متن اصلی ارسال می‌شود.", exc_info=True)
            return await make_request(bot, original)


async def send_delivery(bot, db, chat_id: int, is_test: bool) -> None:
    """استیکر قبل از پیام تحویل کانفیگ."""
    if db is None:
        return
    try:
        file_id = rules.find(db, "delivery:test" if is_test else "delivery:sale")
        if file_id:
            if _pending.get():
                _pending.get()["done"] = True  # دو استیکر پشت سر هم نیاید
            await bot.send_sticker(chat_id, file_id)
    except Exception:
        log.warning("ارسال استیکر تحویل ناموفق بود.", exc_info=True)


def _kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in r] for r in rows])


def install(bot, dp, db, owner_id) -> None:
    rules.init(db)
    text_rules.init(db)
    owner = int(owner_id)
    state = {"waiting": False, "file": None, "last": None}  # file = استیکر یا متن
    stores = {"sticker": rules, "text": text_rules}
    router = Router(name="stickers")

    def is_owner(event):
        return bool(event.from_user) and event.from_user.id == owner

    async def record(bot_, chat_id, key, title):
        value, state["file"] = state["file"], None
        kind = state["kind"]
        shared = rules.pattern(key)
        if kind == "text":
            old = next((v for k, v, _ in text_rules.all_rows(db) if k == shared), None)
            value = text_rules.merge(old, state["pos"], value)
        stores[kind].save(db, shared, value, title)
        state["last"] = (kind, key, shared, value, title)
        markup = _kb([[("🎯 فقط همین یک دکمه", "stk:one")]]) if shared != key else None
        note = " (برای همه‌ی دکمه‌های مشابه، مثلاً همه‌ی پلن‌ها)" if shared != key else ""
        await bot_.send_message(chat_id, f"✅ {'استیکر' if kind == 'sticker' else 'متن'} برای «{title}» ذخیره شد{note}.", reply_markup=markup, parse_mode=None)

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
        if not key or key.startswith(("cb:stk:", "cb:uie:", "cb:uic:", "txt:/sticker", "txt:/text", "txt:/ui")):
            return await handler(event, data)
        if state["waiting"] and is_owner(event) and state["file"]:
            state["waiting"] = False
            await record(data["bot"], message.chat.id, key, title)
        file_id, text = rules.find(db, key), text_rules.find(db, key)
        user = event.from_user
        token = _pending.set({"chat": message.chat.id, "file": file_id, "text": text, "db": db,
                              "user": user.id, "name": user.first_name} if file_id or text else None)
        try:
            return await handler(event, data)
        finally:
            _pending.reset(token)

    @router.message(Command("sticker"), is_owner)
    async def start(message: Message):
        state.update(waiting=True, file=None, kind="sticker")
        await message.answer("استیکر را بفرستید.", parse_mode=None)

    @router.message(F.sticker, is_owner, lambda m: state["waiting"] and state["kind"] == "sticker" and not state["file"])
    async def got_sticker(message: Message):
        state["file"] = message.sticker.file_id
        await message.answer(
            "حالا دکمه‌ای را بزنید که می‌خواهید استیکر قبل از متن آن بیاید.\nیا یکی از این دو را انتخاب کنید:",
            reply_markup=_kb([[(t, f"stk:set:{k}")] for k, t in rules.DELIVERY.items()] + [[("❌ انصراف", "stk:cancel")]]),
            parse_mode=None)

    @router.message(Command("text"), is_owner)
    async def start_text(message: Message):
        state.update(waiting=True, file=None, raw=None, kind="text")
        lines = "\n".join(f"{k}  {v}" for k, v in text_rules.VARIABLES.items())
        await message.answer(
            "متنی که می‌خواهید اضافه شود را بفرستید (متن خود ربات و اعداد و لینک‌ها دست نمی‌خورند). بولد، نقل‌قول، مخفی و… که خود تلگرام دارد حفظ می‌شود.\n\n"
            f"متغیرها (خودکار پر می‌شوند):\n{lines}\n\nلغو: /texts", parse_mode=None)

    @router.message(F.text, is_owner,
                    lambda m: state["waiting"] and state["kind"] == "text" and not state["file"] and not m.text.startswith("/"))
    async def got_text(message: Message):
        state["raw"] = message.html_text
        await message.answer(
            "این متن کجا قرار بگیرد؟",
            reply_markup=_kb([[(t, f"stk:pos:{k}")] for k, t in text_rules.POSITIONS.items()]
                             + [[("❌ انصراف", "stk:cancel")]]),
            parse_mode=None)

    @router.message(Command("texts"), is_owner)
    async def show_texts(message: Message):
        state.update(waiting=False, file=None)
        rows = [[(f"🗑 {title or key}"[:60], f"stk:dtx:{i}")] for i, (key, _v, title) in enumerate(text_rules.all_rows(db))]
        await message.answer("برای برگشتن به متن اصلی بزنید:" if rows else "هنوز متنی تغییر نکرده. /text",
                             reply_markup=_kb(rows) if rows else None, parse_mode=None)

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
        if action == "set" and state["file"] and state["kind"] == "sticker":
            state["waiting"] = False
            await record(call.bot, call.message.chat.id, rest[0], rules.DELIVERY[rest[0]])
        elif action == "pos" and state.get("raw") and state.get("kind") == "text" and rest[0] in text_rules.POSITIONS:
            state.update(file=state["raw"], raw=None, pos=rest[0], waiting=True)
            await call.message.edit_text("حالا دکمه‌ای را بزنید که این متن برای بخش آن است.",
                                         reply_markup=_kb([[("❌ انصراف", "stk:cancel")]]), parse_mode=None)
        elif action == "cancel":
            state.update(waiting=False, file=None)
            await call.message.edit_text("لغو شد.", parse_mode=None)
        elif action == "one" and state["last"]:
            kind, key, shared, value, title = state["last"]
            stores[kind].delete(db, shared)
            stores[kind].save(db, key, value, title)
            state["last"] = None
            await call.message.edit_text(f"✅ فقط برای «{title}».", parse_mode=None)
        elif action == "dtx":
            rows = text_rules.all_rows(db)
            if int(rest[0]) < len(rows):
                text_rules.delete(db, rows[int(rest[0])][0])
            await call.message.edit_text("متن اصلی برگشت ✅", parse_mode=None)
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
