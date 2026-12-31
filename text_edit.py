# -*- coding: utf-8 -*-
"""ویرایش کامل متن هر صفحه (/edit).

مقدارهای خودکار متن (عدد، لینک، کد، نام و مقدار بعد از دونقطه) با {1} و {2} و… جایگزین
می‌شوند و مالک بقیه‌ی متن را آزاد بازنویسی می‌کند. متن تازه فقط وقتی اعمال می‌شود که همه‌ی
بخش‌های ثابت متن ربات همان باشد؛ وگرنه متن اصلی فرستاده می‌شود و عدد اشتباه نشان داده نمی‌شود.
"""
import contextvars
import html
import logging
import re
from collections import OrderedDict

from aiogram import BaseMiddleware, F, Router
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.filters import Command
from aiogram.methods import EditMessageCaption, EditMessageText, SendMessage, SendPhoto
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message,
                           ReplyKeyboardMarkup)

from slim_buttons import plain_text, to_html

log = logging.getLogger("text_edit")

SKIP = ("adm", "uie:", "uic:", "stk:", "slim:", "txe:c")
_TAG = re.compile(r"(<[^<>]*>)")
_VALUE = r"[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s<]+|@[A-Za-z0-9_]{3,}|[0-9۰-۹]+(?:[,٬٫./:\-][0-9۰-۹]+)*"
_SLOT = re.compile(r"\{([0-9۰-۹]{1,2})\}")
_user = contextvars.ContextVar("text_edit_user", default=None)  # (chat_id, نام)


def split(source: str, name: str = ""):
    """(اسکلت متن با {n}، فهرست مقدارها)."""
    values, out = [], []
    pattern = re.compile((re.escape(html.escape(name, quote=False)) + "|" if len(name) > 1 else "") + _VALUE)

    def slot(value):
        values.append(value)
        return "{%d}" % len(values)

    code_depth, after_colon = 0, False
    for part in _TAG.split(source):
        if part.startswith("<"):
            tag = part[1:].lstrip("/").split(">")[0].split(" ")[0]
            if tag in ("code", "pre"):
                code_depth += -1 if part.startswith("</") else 1
            out.append(part)
            continue
        if code_depth > 0:  # لینک و کانفیگ: کل محتوا خودکار است
            out.append(slot(part) if part.strip() else part)
            continue
        for n, line in enumerate(part.split("\n")):
            if n:
                out.append("\n")
                after_colon = False
            head, value = "", line
            if not after_colon:
                found = re.search(r"[:：](?!//)", line)
                if found and not pattern.search(line[:found.end()].rstrip(":：") + " "):
                    head, value, after_colon = line[:found.end()], line[found.end():], True
                elif found:
                    head, value, after_colon = "", line, False
            text = value.strip()
            if after_colon and text and len(text) <= 40 and not pattern.search(text):
                lead = value[:len(value) - len(value.lstrip())]
                out.append(head + lead + slot(text) + value[len(value.rstrip()):])
                after_colon = False
                continue
            if text:
                after_colon = False
            out.append(head + pattern.sub(lambda m: slot(m.group(0)), value))
    return "".join(out), values


def _number(text: str) -> int:
    return int(text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))


def fill(template: str, values: list) -> str:
    def put(match):
        n = _number(match.group(1))
        return values[n - 1] if 0 < n <= len(values) else match.group(0)

    return _SLOT.sub(put, template)


def check(template: str, count: int):
    """(شماره‌های جا افتاده، شماره‌های ناشناخته)."""
    used = {_number(x) for x in _SLOT.findall(template)}
    wanted = set(range(1, count + 1))
    return sorted(wanted - used), sorted(used - wanted)


def init(db) -> None:
    with db._get_conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS ui_templates (skeleton TEXT PRIMARY KEY, template TEXT)")


def get(db, skeleton: str):
    with db._get_conn() as c:
        row = c.execute("SELECT template FROM ui_templates WHERE skeleton=?", (skeleton,)).fetchone()
    return row[0] if row else None


def put(db, skeleton: str, template) -> None:
    with db._get_conn() as c:
        if template is None:
            c.execute("DELETE FROM ui_templates WHERE skeleton=?", (skeleton,))
        else:
            c.execute("INSERT OR REPLACE INTO ui_templates (skeleton, template) VALUES (?, ?)",
                      (skeleton, template))


class State:
    def __init__(self, db, owner_id):
        self.db, self.owner = db, int(owner_id)
        self.editing = False
        self.screens = OrderedDict()  # شماره -> (اسکلت، مقدارها)
        self.seq = 0
        self.pending = None  # {"skeleton", "values", "template"}

    def snapshot(self, skeleton, values) -> int:
        self.seq += 1
        self.screens[self.seq] = (skeleton, values)
        while len(self.screens) > 100:
            self.screens.popitem(last=False)
        return self.seq


class Apply(BaseRequestMiddleware):
    def __init__(self, state):
        self.s = state

    async def __call__(self, make_request, bot, method):
        try:
            new, extra = self._rewrite(bot, method)
        except Exception:  # متن دلخواه هرگز نباید جلوی پاسخ ربات را بگیرد
            log.warning("اعمال متن دلخواه ناموفق بود.", exc_info=True)
            new, extra = method, None
        try:
            result = await make_request(bot, new)
        except Exception as exc:
            if new is method or "not modified" in str(exc):
                raise
            log.warning("متن دلخواه پذیرفته نشد؛ متن اصلی فرستاده می‌شود: %s", exc)
            result = await make_request(bot, method)
        if extra is not None:
            await make_request(bot, SendMessage(chat_id=method.chat_id, text="📝 متن پیام بالا",
                                                reply_markup=extra, parse_mode=None))
        return result

    def _rewrite(self, bot, method):
        if not isinstance(method, (SendMessage, EditMessageText, SendPhoto, EditMessageCaption)):
            return method, None
        chat_id = method.chat_id
        if not isinstance(chat_id, int) or chat_id <= 0:
            return method, None
        is_caption = isinstance(method, (SendPhoto, EditMessageCaption))
        field, entities = ("caption", "caption_entities") if is_caption else ("text", "entities")
        text = getattr(method, field, None)
        markup = method.reply_markup
        rows = markup.inline_keyboard if isinstance(markup, InlineKeyboardMarkup) else []
        if (not text or getattr(method, entities, None)
                or any(str(b.callback_data or "").startswith(SKIP) for row in rows for b in row)):
            return method, None
        mode = method.parse_mode
        if not isinstance(mode, (str, type(None))):
            mode = bot.default.parse_mode
        user = _user.get()
        skeleton, values = split(to_html(text, mode), user[1] if user and user[0] == chat_id else "")
        update, extra = {}, None
        template = get(self.s.db, skeleton)
        if template is not None:
            update = {field: fill(template, values), "parse_mode": "HTML"}
        if self.s.editing and chat_id == self.s.owner:
            button = [InlineKeyboardButton(text="📝 ویرایش متن",
                                           callback_data=f"txe:e:{self.s.snapshot(skeleton, values)}")]
            if isinstance(markup, ReplyKeyboardMarkup):
                extra = InlineKeyboardMarkup(inline_keyboard=[button])
            elif markup is None or rows:
                update["reply_markup"] = InlineKeyboardMarkup(inline_keyboard=[*rows, button])
        return (method.model_copy(update=update) if update else method), extra


class _Who(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        token = _user.set((user.id, user.first_name or "") if user else None)
        try:
            return await handler(event, data)
        finally:
            _user.reset(token)


def _kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in r]
                                                 for r in rows])


def create_router(state) -> Router:
    router = Router(name="text_edit")
    s = state

    def is_owner(event):
        return bool(event.from_user) and event.from_user.id == s.owner

    @router.message(Command("edit"), is_owner)
    async def toggle(message: Message):
        s.editing, s.pending = not s.editing, None
        await message.answer(
            "ویرایش متن روشن شد. هر صفحه‌ای را باز کنید و «📝 ویرایش متن» را بزنید. خاموش کردن: /edit"
            if s.editing else "ویرایش متن خاموش شد.", parse_mode=None,
            reply_markup=_kb([[("بستن", "txe:c:no")]]))

    @router.callback_query(F.data.startswith("txe:e:"), is_owner)
    async def start(call: CallbackQuery):
        screen = s.screens.get(int(call.data.split(":")[2]))
        if not screen:
            await call.answer("این صفحه قدیمی است؛ دوباره بازش کنید.", show_alert=True)
            return
        skeleton, values = screen
        current = get(s.db, skeleton)
        s.pending = {"skeleton": skeleton, "values": values, "template": None}
        await call.answer()
        legend = "\n".join("{%d} = %s" % (i, plain_text(v)[:60]) for i, v in enumerate(values, 1))
        await call.message.answer(
            "پیام بعدی متن فعلی است. آن را کپی کنید، هر جایش را خواستید عوض کنید و بفرستید.\n"
            + (f"\nاین‌ها خودکار پر می‌شوند؛ نگه‌شان دارید:\n{legend}" if values else "\nاین متن مقدار خودکار ندارد."),
            parse_mode=None)
        buttons = [[("❌ انصراف", "txe:c:no")]]
        if current is not None:
            buttons.insert(0, [("♻️ برگشت به متن اصلی", "txe:c:reset")])
        await call.message.answer(current if current is not None else skeleton, parse_mode="HTML",
                                  reply_markup=_kb(buttons))

    def waiting(message: Message):
        return bool(s.pending and is_owner(message) and message.chat.type == "private"
                    and message.text and not message.text.startswith("/"))

    @router.message(waiting)
    async def receive(message: Message):
        p = s.pending
        template = message.html_text
        missing, unknown = check(template, len(p["values"]))
        if unknown:
            await message.answer("این شماره‌ها وجود ندارند: " + " ".join("{%d}" % n for n in unknown)
                                 + "\nمتن را اصلاح کنید و دوباره بفرستید.", parse_mode=None,
                                 reply_markup=_kb([[("❌ انصراف", "txe:c:no")]]))
            return
        p["template"] = template
        note = ""
        if missing:
            note = ("\n\n⚠️ این مقدارها در متن شما نیست و دیگر نشان داده نمی‌شوند: "
                    + "، ".join(plain_text(p["values"][n - 1])[:40] for n in missing))
        await message.answer("پیش‌نمایش:", parse_mode=None, reply_markup=_kb([[("بستن", "txe:c:close")]]))
        await message.answer(fill(template, p["values"]), parse_mode="HTML",
                             reply_markup=_kb([[("✅ ذخیره", "txe:c:save"), ("❌ انصراف", "txe:c:no")]]))
        if note:
            await message.answer(note.strip(), parse_mode=None, reply_markup=_kb([[("بستن", "txe:c:close")]]))

    @router.callback_query(F.data.startswith("txe:c:"), is_owner)
    async def control(call: CallbackQuery):
        action = call.data.split(":")[2]
        if action == "close":
            await call.answer()
            await call.message.delete()
            return
        p, s.pending = s.pending, None
        if action == "save" and p and p["template"] is not None:
            put(s.db, p["skeleton"], p["template"])
            done = "ذخیره شد ✅ صفحه را دوباره باز کنید."
        elif action == "reset" and p:
            put(s.db, p["skeleton"], None)
            done = "متن اصلی برگشت ✅"
        else:
            done = "بسته شد."
        await call.answer(done, show_alert=action in ("save", "reset"))
        await call.message.edit_reply_markup(reply_markup=None)

    return router


def install(bot, dp, db, owner_id) -> None:
    """باید قبل از میان‌افزار استیکر/متن ثبت شود تا متن خام ربات را ببیند."""
    init(db)
    state = State(db, owner_id)
    who = _Who()
    dp.message.outer_middleware(who)
    dp.callback_query.outer_middleware(who)
    bot.session.middleware(Apply(state))
    dp.include_router(create_router(state))
