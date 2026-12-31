# -*- coding: utf-8 -*-
"""دکمه‌های باریک داخل خود پیام (دکمه‌های Rich Message، Bot API 10.3).

کیبورد شیشه‌ای هر پیام متنی در لحظه‌ی ارسال به ردیف دکمه‌ی داخل پیام تبدیل می‌شود.
پیش‌فرض خاموش است (/slim). در حالت خودکار، فقط برای کاربری فعال می‌شود که دکمه‌ی داخل
پیام آزمایشی را زده باشد (تلگرام قدیمی آن دکمه را ندارد و سبک قبلی می‌ماند). اگر تلگرام نپذیرد، همان پیام با دکمه‌ی معمولی فرستاده می‌شود.
پیام‌های عکس‌دار و صفحه‌های مدیریت دست نمی‌خورند.
"""
import html
import logging
import re
from collections import OrderedDict
from html.parser import HTMLParser
from typing import Any, Optional

from aiogram import BaseMiddleware, F, Router
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.filters import Command
from aiogram.methods import (DeleteMessage, EditMessageReplyMarkup, EditMessageText, SendMessage,
                             TelegramMethod)
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from invoice import md_to_html

log = logging.getLogger("slim_buttons")

SETTING = "slim_buttons_mode"
MODES = (("off", "🔴 خاموش"), ("owner", "👤 فقط خودم (آزمایشی)"), ("all", "🌐 خودکار: هر کسی تلگرامش پشتیبانی کند"))
OK_KEY, ASKED_KEY = "slim_ok_{}", "slim_asked_{}"
PROBE = "✨ ظاهر تازه‌ی دکمه‌ها آماده است.\nبرای فعال شدن، دکمه‌ی زیر را بزنید."
PROBE_BUTTON = "✅ فعال کن"
# صفحه‌های مدیریت متن پیام را دوباره می‌خوانند و ویرایش می‌کنند؛ معمولی می‌مانند
ADMIN_PREFIXES = ("adm", "uie:", "uic:", "stk:", "slim:", "txe:c")
ACTIONS = ("callback_data", "url", "web_app", "login_url", "switch_inline_query",
           "switch_inline_query_current_chat", "switch_inline_query_chosen_chat", "copy_text")
MAX_CHARS = 30000
CACHE = 3000


class SendSlim(TelegramMethod[Message]):
    """بدون وابستگی به نسخه‌ی aiogram نصب‌شده."""

    __returning__ = Message
    __api_method__ = "sendRichMessage"

    chat_id: int
    rich_message: dict
    message_thread_id: Optional[int] = None
    disable_notification: Optional[Any] = None
    protect_content: Optional[Any] = None
    reply_parameters: Optional[Any] = None


class EditSlim(TelegramMethod[Message]):
    __returning__ = Message
    __api_method__ = "editMessageText"

    chat_id: int
    message_id: int
    rich_message: dict


# ---------- متن HTML تلگرام ← بلوک‌های Rich Message ----------
_STYLES = {"b": "bold", "strong": "bold", "i": "italic", "em": "italic", "u": "underline",
           "ins": "underline", "s": "strikethrough", "strike": "strikethrough", "del": "strikethrough",
           "code": "code", "tg-spoiler": "spoiler"}


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.segments = []  # (نوع بلوک، متن، سبک‌های فعال)
        self.stack = []     # (تگ، سبک یا None)
        self.block = "paragraph"
        self.quote_no = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        mark = None
        if tag in _STYLES:
            mark = (_STYLES[tag],)
        elif tag == "span" and attrs.get("class") == "tg-spoiler":
            mark = ("spoiler",)
        elif tag == "a" and attrs.get("href"):
            mark = ("url", attrs["href"])
        elif tag == "tg-emoji" and attrs.get("emoji-id"):
            mark = ("custom_emoji", attrs["emoji-id"])
        elif tag in ("blockquote", "pre"):
            self.block = tag
            self.quote_no += 1
        self.stack.append((tag, mark))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i]
                break
        if tag in ("blockquote", "pre"):
            self.block = "paragraph"

    def handle_data(self, data):
        kind = (self.block, self.quote_no if self.block != "paragraph" else 0)
        marks = tuple(m for _, m in self.stack if m)
        self.segments.append((kind, data, marks))


def _rich_text(parts):
    out = []
    for text, marks in parts:
        node = text
        for mark in reversed(marks):
            if mark[0] == "url":
                node = {"type": "url", "text": node, "url": mark[1]}
            elif mark[0] == "custom_emoji":
                node = {"type": "custom_emoji", "custom_emoji_id": mark[1], "alternative_text": text}
            else:
                node = {"type": mark[0], "text": node}
        out.append(node)
    return out[0] if len(out) == 1 else out


def _strip(parts):
    """خط‌های خالی ابتدا و انتهای بلوک را برمی‌دارد."""
    parts = [list(p) for p in parts]
    while parts and not parts[0][0].strip("\n "):
        parts.pop(0)
    while parts and not parts[-1][0].strip("\n "):
        parts.pop()
    if parts:
        parts[0][0] = parts[0][0].lstrip("\n")
        parts[-1][0] = parts[-1][0].rstrip("\n ")
    return [tuple(p) for p in parts]


def text_blocks(source: str) -> list:
    parser = _Parser()
    parser.feed(source)
    parser.close()
    groups = []
    for kind, data, marks in parser.segments:
        # خط خالی در متن عادی، پاراگراف تازه می‌سازد
        pieces = re.split(r"\n[ \t]*\n", data) if kind[0] == "paragraph" else [data]
        for n, piece in enumerate(pieces):
            if n or not groups or groups[-1][0] != kind:
                groups.append((kind, []))
            if piece:
                groups[-1][1].append((piece, marks))
    blocks = []
    for (name, _), parts in groups:
        parts = _strip(parts)
        if not parts:
            continue
        text = _rich_text(parts)
        if name == "blockquote":
            blocks.append({"type": "blockquote", "blocks": [{"type": "paragraph", "text": text}]})
        elif name == "pre":
            blocks.append({"type": "pre", "text": text})
        else:
            blocks.append({"type": "paragraph", "text": text})
    return blocks


def to_html(text: str, parse_mode) -> str:
    mode = str(parse_mode or "").upper()
    if mode == "HTML":
        return text
    if mode.startswith("MARKDOWN"):
        kept = []

        def keep(match):
            kept.append(match.group(1))
            return f"\x00{len(kept) - 1}\x00"

        out = md_to_html(re.sub(r"\\([_*`\[\]()~>#+\-=|{}.!\\])", keep, text))
        return re.sub("\x00(\\d+)\x00", lambda m: html.escape(kept[int(m.group(1))], quote=False), out)
    return html.escape(text, quote=False)


def plain_text(source: str) -> str:
    return html.unescape(re.sub(r"<[^<>]*>", "", source))


def button_blocks(rows) -> Optional[list]:
    """ردیف‌های کیبورد ← بلوک دکمه؛ None یعنی دکمه‌ای هست که داخل پیام پشتیبانی نمی‌شود."""
    blocks = []
    for row in rows:
        buttons = []
        for button in row:
            data = button.model_dump(exclude_none=True)
            action = next((a for a in ACTIONS if a in data), None)
            if action is None:
                return None
            label = data.get("text", "")
            icon = data.get("icon_custom_emoji_id")
            if icon:
                label = [{"type": "custom_emoji", "custom_emoji_id": icon, "alternative_text": "▫️"}, " " + label]
            item = {"text": label, action: data[action]}
            if data.get("style"):
                item["style"] = data["style"]
            buttons.append(item)
        for start in range(0, len(buttons), 8):
            blocks.append({"type": "buttons", "buttons": buttons[start:start + 8]})
    return blocks


def rich_message(source: str, rows) -> Optional[dict]:
    buttons = button_blocks(rows)
    if buttons is None:
        return None
    message = {"blocks": text_blocks(source) + buttons}
    first = next((c for c in plain_text(source) if c.isalpha()), "")
    if "\u0600" <= first <= "\u06ff":
        message["is_rtl"] = True
    return message


def _is_admin_screen(rows) -> bool:
    return any(str(b.callback_data or "").startswith(ADMIN_PREFIXES) for row in rows for b in row)


class Slim(BaseRequestMiddleware):
    def __init__(self, db, owner_id):
        self.db, self.owner = db, owner_id
        self.cache = OrderedDict()  # (chat, message) -> {"html", "markup"}

    def enabled(self, chat_id) -> bool:
        if not isinstance(chat_id, int) or chat_id <= 0:
            return False
        mode = self.db.get_setting(SETTING, "off")
        if mode == "all":
            return self.db.get_setting(OK_KEY.format(chat_id), "0") == "1"
        return mode == "owner" and chat_id == self.owner

    def remember(self, chat_id, message_id, source, markup):
        self.cache[(chat_id, message_id)] = {"html": source, "markup": markup}
        self.cache.move_to_end((chat_id, message_id))
        while len(self.cache) > CACHE:
            self.cache.popitem(last=False)

    def _convert(self, bot, method):
        """(متد تازه، متن HTML، کیبورد) یا None."""
        if not self.enabled(getattr(method, "chat_id", None)):
            return None
        markup = method.reply_markup
        if not isinstance(markup, InlineKeyboardMarkup) or method.entities or _is_admin_screen(markup.inline_keyboard):
            return None
        mode = method.parse_mode
        if not isinstance(mode, (str, type(None))):  # پیش‌فرض خود بات
            mode = bot.default.parse_mode
        source = to_html(method.text, mode)
        if len(source) > MAX_CHARS:
            return None
        payload = rich_message(source, markup.inline_keyboard)
        if payload is None:
            return None
        if isinstance(method, EditMessageText):
            if not method.message_id:
                return None
            new = EditSlim(chat_id=method.chat_id, message_id=method.message_id, rich_message=payload)
        else:
            extra = {}
            for name in ("message_thread_id", "disable_notification", "protect_content", "reply_parameters"):
                value = getattr(method, name, None)
                if isinstance(value, (bool, int)) or (name == "reply_parameters" and value is not None):
                    extra[name] = value
            new = SendSlim(chat_id=method.chat_id, rich_message=payload, **extra)
        return new, source, markup

    async def __call__(self, make_request, bot, method):
        if isinstance(method, (SendMessage, EditMessageText)):
            try:
                converted = self._convert(bot, method)
            except Exception:
                log.warning("ساخت دکمه‌ی باریک ناموفق بود.", exc_info=True)
                converted = None
            if converted:
                new, source, markup = converted
                try:
                    result = await make_request(bot, new)
                except Exception as exc:
                    if "not modified" in str(exc):
                        raise
                    log.warning("دکمه‌ی باریک پذیرفته نشد؛ پیام معمولی فرستاده می‌شود: %s", exc)
                else:
                    message_id = getattr(result, "message_id", None) or getattr(method, "message_id", None)
                    self.remember(method.chat_id, message_id, source, markup)
                    return result
            if isinstance(method, EditMessageText):
                return await self._classic_edit(make_request, bot, method)
        elif isinstance(method, EditMessageReplyMarkup):
            entry = self.cache.get((method.chat_id, method.message_id))
            if entry:  # دکمه‌ها داخل متن‌اند؛ باید خود پیام ویرایش شود
                markup = method.reply_markup
                payload = rich_message(entry["html"], markup.inline_keyboard if markup else [])
                if payload is not None:
                    result = await make_request(bot, EditSlim(
                        chat_id=method.chat_id, message_id=method.message_id, rich_message=payload))
                    entry["markup"] = markup
                    return result
        elif isinstance(method, DeleteMessage):
            self.cache.pop((method.chat_id, method.message_id), None)
        return await make_request(bot, method)

    async def _classic_edit(self, make_request, bot, method):
        key = (method.chat_id, method.message_id)
        was_slim = key in self.cache
        try:
            result = await make_request(bot, method)
        except Exception as exc:
            if not was_slim or "not modified" in str(exc):
                raise
            # تلگرام ویرایش پیام غنی به متن ساده را نپذیرفت: پیام از نو فرستاده می‌شود
            result = await make_request(bot, SendMessage(
                chat_id=method.chat_id, text=method.text, parse_mode=method.parse_mode,
                entities=method.entities, reply_markup=method.reply_markup))
            try:
                await make_request(bot, DeleteMessage(chat_id=method.chat_id, message_id=method.message_id))
            except Exception:
                log.debug("could not delete the old message", exc_info=True)
        self.cache.pop(key, None)
        return result


class _Restore(BaseMiddleware):
    """پیام غنی متن و کیبورد ندارد؛ برای کدهایی که آن‌ها را می‌خوانند برگردانده می‌شود."""

    def __init__(self, slim):
        self.slim = slim

    async def __call__(self, handler, event, data):
        message = getattr(event, "message", None)
        chat = getattr(message, "chat", None)
        entry = chat and self.slim.cache.get((chat.id, message.message_id))
        if entry and not getattr(message, "text", None):
            message = message.model_copy(update={"text": plain_text(entry["html"]),
                                                 "reply_markup": entry["markup"]})
            event = event.model_copy(update={"message": message})
        return await handler(event, data)


async def send_probe(bot, db, chat_id: int) -> None:
    """پیام آزمایشی؛ فقط تلگرام جدید دکمه‌اش را نشان می‌دهد."""
    button = [InlineKeyboardButton(text=PROBE_BUTTON, callback_data="slimok")]
    try:
        await bot(SendSlim(chat_id=chat_id, rich_message=rich_message(html.escape(PROBE), [button])))
    except Exception as exc:
        log.warning("پیام آزمایشی دکمه‌ی باریک فرستاده نشد: %s", exc)
        return
    db.set_setting(ASKED_KEY.format(chat_id), "1")


class _Offer(BaseMiddleware):
    """بعد از اولین /start هر کاربر، یک بار پیام آزمایشی فرستاده می‌شود."""

    def __init__(self, db):
        self.db = db

    async def __call__(self, handler, event, data):
        result = await handler(event, data)
        chat = getattr(event, "chat", None)
        if ((getattr(event, "text", None) or "").startswith("/start") and chat is not None
                and chat.type == "private" and self.db.get_setting(SETTING, "off") == "all"
                and self.db.get_setting(ASKED_KEY.format(chat.id), "0") != "1"):
            await send_probe(data.get("bot"), self.db, chat.id)
        return result


def _menu(mode: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=("✅ " if key == mode else "") + title, callback_data=f"slim:{key}")]
        for key, title in MODES])


ABOUT = ("▫️ دکمه‌های باریک داخل پیام\n\n"
         "اول «فقط خودم» را بزنید و امتحان کنید. بعد «خودکار» را بزنید: هر کاربر بعد از /start "
         "یک پیام آزمایشی می‌گیرد و فقط اگر دکمه‌اش را بزند سبک جدید می‌بیند.\n"
         "هر کاربر با /style می‌تواند سبک را عوض کند.")


def create_router(db, owner_id) -> Router:
    router = Router()

    @router.message(Command("slim"), F.from_user.id == owner_id)
    async def slim_menu(message: Message):
        await message.answer(ABOUT, reply_markup=_menu(db.get_setting(SETTING, "off")), parse_mode=None)

    @router.callback_query(F.data.startswith("slim:"), F.from_user.id == owner_id)
    async def slim_set(call: CallbackQuery):
        mode = call.data.split(":", 1)[1]
        if mode in dict(MODES):
            db.set_setting(SETTING, mode)
            try:
                await call.message.edit_reply_markup(reply_markup=_menu(mode))
            except Exception:
                log.debug("menu unchanged", exc_info=True)
        await call.answer("ذخیره شد")

    @router.callback_query(F.data == "slimok")
    async def slim_accept(call: CallbackQuery):
        db.set_setting(OK_KEY.format(call.from_user.id), "1")
        await call.answer("فعال شد ✅", show_alert=False)
        try:
            await call.message.delete()
        except Exception:
            log.debug("could not delete the probe", exc_info=True)
        await call.message.answer("✅ دکمه‌های جدید فعال شد. برای دیدن‌شان /start را بزنید.\n"
                                  "برگشت به سبک قبلی: /style", parse_mode=None)

    @router.message(Command("style"), F.chat.type == "private")
    async def style(message: Message):
        uid = message.from_user.id
        if db.get_setting(OK_KEY.format(uid), "0") == "1":
            db.set_setting(OK_KEY.format(uid), "0")
            await message.answer("سبک قبلی دکمه‌ها فعال شد. /start", parse_mode=None)
        elif db.get_setting(SETTING, "off") == "all":
            await send_probe(message.bot, db, message.chat.id)
        else:
            await message.answer("فعلاً فقط سبک معمولی دکمه‌ها فعال است.", parse_mode=None)

    return router


def install(bot, dp, db, owner_id) -> None:
    """باید بعد از بقیه‌ی میان‌افزارهای ارسال ثبت شود تا کیبورد نهایی را ببیند."""
    slim = Slim(db, owner_id)
    bot.session.middleware(slim)
    dp.callback_query.outer_middleware(_Restore(slim))
    dp.message.outer_middleware(_Offer(db))
    dp.include_router(create_router(db, owner_id))
