# -*- coding: utf-8 -*-
"""Owner-only in-chat button editor (/ui) and the outgoing-keyboard middleware."""
import html
import itertools
import logging
from collections import OrderedDict

from aiogram import F, Router
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, Message, ReplyKeyboardMarkup

import bot_commands
import first_buy_admin
import inbound_picker
import slash_menu
import slim_buttons
import step_back
import end_watch_admin
import text_edit
import stickers
from i18n import tr
import ui_overrides as ui

log = logging.getLogger("ui_editor")


class _State:
    def __init__(self, db, owner_id):
        self.db, self.owner = db, int(owner_id)
        self.editing = False
        self.pending = None            # waiting for a text from the owner
        self.snaps = OrderedDict()     # id -> original rows of one screen
        self.seen = OrderedDict()      # callback_data -> text (for shortcuts)
        self.ids = itertools.count(1)
        self.reply_sids = set()        # snapshots of bottom (reply) keyboards
        self.reply_rows = None         # last bottom keyboard shown to the owner
        ui.init(db)

    def snapshot(self, rows):
        sid = str(next(self.ids))
        self.snaps[sid] = rows
        while len(self.snaps) > 100:
            self.snaps.popitem(last=False)
        return sid

    def screen(self, sid):
        return ui.screen_id(self.snaps[sid], sid not in self.reply_sids)


# دکمه‌های منوی اصلی: تنظیم -> متن پیش‌فرض
MENU_DEFAULTS = {
    "btn_buy": "🛒 خرید کانفیگ", "btn_test": "🧪 کانفیگ تست رایگان", "btn_my_orders": "🧾 حساب کاربری من",
    "btn_referral": "🤝 زیرمجموعه‌گیری من", "btn_wheel": "🎡 گردونه شانس", "btn_tutorial": "📚 آموزش",
    "btn_contact": "📞 ارتباط با پشتیبانی", "btn_admin_panel": "⚙️ پنل مدیریت",
    "btn_reseller_panel": "🧑‍💼 پنل نمایندگی", "btn_reseller_tiers": "🤝 نمایندگی",
    "btn_reseller_request": "🏪 درخواست نمایندگی سطح ۲",
    "btn_commission_reseller_request": "💼 درخواست نمایندگی کمیسیونی", "miniapp_button_text": "✨ مینی‌اپ فروشگاه",
}


def menu_aliases(db) -> dict:
    """متن پیش‌فرض و فعلی (و ترجمه‌شده‌ی) هر دکمه‌ی منو -> کلید ثابت آن."""
    settings = db.get_all_settings()
    aliases = {}
    for key, default in MENU_DEFAULTS.items():
        current = (settings.get(key) or default).strip()
        for text in (default, current, settings.get(key) or default):
            aliases[text] = aliases[tr(text)] = "menu." + key
    return aliases


def _refresh_menu(db) -> None:
    try:
        aliases = menu_aliases(db)
        ui.set_aliases(aliases)
        ui.migrate_menu_rules(db, aliases)
    except Exception:
        log.exception("menu alias refresh failed")


class OverrideMiddleware(BaseRequestMiddleware):
    def __init__(self, state):
        self.s = state

    async def __call__(self, make_request, bot, method):
        try:
            method = self._rewrite(method)
        except Exception:  # a broken rule must never stop the bot from answering
            log.exception("button override failed")
        return await make_request(bot, method)

    def _rewrite(self, method):
        markup = getattr(method, "reply_markup", None)
        if isinstance(markup, InlineKeyboardMarkup):
            field, inline = "inline_keyboard", True
        elif isinstance(markup, ReplyKeyboardMarkup):
            field, inline = "keyboard", False
        else:
            return method
        _refresh_menu(self.s.db)
        rows = [[b.model_dump(exclude_none=True) for b in row] for row in getattr(markup, field)]
        if any(b.get("callback_data", "").startswith(("uie:", "uic:")) for row in rows for b in row):
            return method
        for row in rows:
            for b in row:
                data = b.get("callback_data", "")
                if data and ui.pattern_key("cb:" + data) == "cb:" + data:
                    self.s.seen[data] = b.get("text", data)
        while len(self.s.seen) > 200:
            self.s.seen.popitem(last=False)
        rules, extra = ui.load(self.s.db)
        if not inline and str(getattr(method, "chat_id", "")) == str(self.s.owner):
            self.s.reply_rows = rows
        layout = ui.get_layout(self.s.db, ui.screen_id(rows, inline))
        new = ui.apply(rows, rules, extra, inline, layout)
        if self.s.editing and rows and str(getattr(method, "chat_id", "")) == str(self.s.owner):
            text = "✏️ ویرایش دکمه‌های این صفحه"
            sid = self.s.snapshot(rows)
            new.append([{"text": text, "callback_data": f"uie:s:{sid}"}] if inline else [])
            new = [r for r in new if r]
        if new == rows or (not inline and not new):
            return method
        data = markup.model_dump(exclude_none=True)
        data[field] = new
        return method.model_copy(update={"reply_markup": type(markup).model_validate(data)})


def _kb(rows):
    return InlineKeyboardMarkup.model_validate(
        {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]})


def _screen_kb(s, sid):
    rules, extra = ui.load(s.db)
    rows, flat = [], [b for r in s.snaps[sid] for b in r]
    for i, b in enumerate(flat):
        key = ui.raw_key(b)
        hidden = ui.find_rule(rules, s.screen(sid), key).get("hidden")
        rows.append([(("🚫 " if hidden else "") + b["text"], f"uie:b:{sid}:{i}:x")])
    for e in extra:
        if e["screen"] == s.screen(sid):
            rows.append([(f"🗑 حذف «{e['text']}»", f"uie:d:{sid}:{e['id']}")])
    rows.append([("▦ تعداد دکمه در هر ردیف", f"uie:c:{sid}")])
    rows.append([("♻️ چیدمان پیش‌فرض", f"uie:z:{sid}")])
    rows.append([("➕ دکمه لینک", f"uie:u:{sid}"), ("➕ میانبر", f"uie:m:{sid}")])
    return _kb(rows)


def _button_kb(sid, i, scope):
    base = f"uie:%s:{sid}:{i}:{scope}"
    return _kb([
        [("🔵 آبی", base % "primary"), ("🟢 سبز", base % "success")],
        [("🔴 قرمز", base % "danger"), ("⚪️ ساده", base % "none")],
        [("🙈 خاموش", base % "off"), ("👁 روشن", base % "on")],
        [("⬆️ جلوتر", base % "up"), ("⬇️ عقب‌تر", base % "down")],
        [("✏️ تغییر متن", base % "name"), ("♻️ پیش‌فرض", base % "reset")],
        [("دامنه: " + ("همه دکمه‌های مشابه" if scope == "p" else "فقط همین دکمه"),
          f"uie:b:{sid}:{i}:{'x' if scope == 'p' else 'p'}")],
        [("⬅️ بازگشت", f"uie:s:{sid}")],
    ])


def create_router(state) -> Router:
    router = Router(name="ui_editor")
    s = state

    def is_owner(event):
        return event.from_user and event.from_user.id == s.owner

    # دکمه‌های پیام تحویل (سبک «دکمه‌ای») برای همه‌ی مشتری‌ها
    @router.callback_query(F.data.startswith(("dlv:", "dlvt:")))
    async def delivery_buttons(call: CallbackQuery):
        _refresh_menu(s.db)
        if not call.data.endswith(":qr"):
            await call.answer()
            return
        msg = call.message
        links = [e.extract_from(msg.text) for e in (getattr(msg, "entities", None) or []) if e.type == "code"]
        link = next((x for x in links if "://" in x), None)
        from config_delivery import qr_bytes_with_fallback
        qr = await qr_bytes_with_fallback(link, s.db) if link else None
        if not qr:
            await call.answer("ساخت QR ممکن نشد.", show_alert=True)
            return
        await call.answer()
        await msg.answer_photo(BufferedInputFile(qr, filename="config_qr.png"))

    @router.message(Command("ui"), is_owner)
    async def toggle(message: Message):
        _refresh_menu(s.db)
        s.editing, s.pending = not s.editing, None
        await message.answer(
            "حالت ویرایش روشن شد. حالا /start بزنید و زیر هر صفحه دکمه ✏️ را ببینید."
            if s.editing else "حالت ویرایش خاموش شد.")

    @router.message(Command("uimenu"), is_owner)
    async def bottom_menu(message: Message):
        _refresh_menu(s.db)
        if not s.reply_rows:
            await message.answer("اول /start بزنید تا منوی پایین صفحه نمایش داده شود، بعد /uimenu.")
            return
        sid = s.snapshot(s.reply_rows)
        s.reply_sids.add(sid)
        await message.answer("دکمه‌های منوی اصلی (بعد از تغییر /start بزنید):", reply_markup=_screen_kb(s, sid))

    def bottom_extra(message: Message):
        if not message.text or message.chat.type != "private":
            return False
        for e in ui.load(s.db)[1]:
            if e["screen"].startswith("reply:") and e["text"] == message.text:
                return {"extra": e}
        return False

    # A button added to the bottom menu answers with the matching inline button.
    @router.message(bottom_extra)
    async def open_extra(message: Message, extra: dict):
        _refresh_menu(s.db)
        await message.answer(html.escape(extra["text"]), reply_markup=InlineKeyboardMarkup.model_validate(
            {"inline_keyboard": [[ui.extra_button(extra)]]}))

    def commands_kb():
        import keyboards as kb
        main = s.is_main_bot
        items = kb._menu_items(s.db, False, False, main, main, main)
        on = slash_menu.chosen(s.db)
        return _kb([[(("✅ " if k in on else "❌ ") + slash_menu.label(t), f"uic:{k}")]
                    for k, t, _s in items if k in slash_menu.COMMANDS and k != "btn_admin_panel"])

    @router.message(Command("uicommands"), is_owner)
    async def choose_commands(message: Message):
        _refresh_menu(s.db)
        await message.answer("منوی «/» کاربران («شروع» همیشه هست). برای روشن/خاموش کردن بزنید:",
                             reply_markup=commands_kb())

    @router.callback_query(F.data.startswith("uic:"), is_owner)
    async def toggle_command(call: CallbackQuery):
        _refresh_menu(s.db)
        slash_menu.toggle(s.db, call.data.split(":", 1)[1])
        bot_commands.schedule_sync(call.bot, s.db, s.is_main_bot)
        await call.message.edit_reply_markup(reply_markup=commands_kb())
        await call.answer("ذخیره شد")

    @router.callback_query(F.data.startswith("ptb:"))
    async def table_header(call: CallbackQuery):
        _refresh_menu(s.db)
        await call.answer()

    @router.message(Command("table"), is_owner)
    async def table_mode(message: Message):
        _refresh_menu(s.db)
        on = s.db.get_setting("buy_product_layout", "classic") != "table"
        s.db.set_setting("buy_product_layout", "table" if on else "classic")
        await message.answer("چیدمان جدولی محصولات روشن شد ✅" if on else "چیدمان محصولات به حالت ساده برگشت.")

    @router.message(Command("uireset"), is_owner)
    async def reset_all(message: Message):
        _refresh_menu(s.db)
        with s.db._get_conn() as c:
            c.execute("DELETE FROM ui_rules")
            c.execute("DELETE FROM ui_extra")
            c.execute("DELETE FROM ui_layout")
        s.pending = None
        await message.answer("همه تغییرات دکمه‌ها به حالت اول برگشت.")

    @router.message(lambda m: s.pending and is_owner(m) and m.chat.type == "private"
                    and m.text and not m.text.startswith("/"))
    async def receive_text(message: Message):
        _refresh_menu(s.db)
        kind, arg = s.pending
        text = message.text.strip()
        if kind == "name":
            ui.set_rule(s.db, arg, label=text[:64])
        elif kind == "cols":
            cols = ui.parse_cols(text)
            if not cols:
                await message.answer("فقط عدد ۱ تا ۸ با فاصله بفرستید؛ مثلا: 3 2 1")
                return
            ui.set_layout(s.db, arg, ui.get_layout(s.db, arg)["order"], cols)
        else:  # url: "title | https://..."
            title, _, url = (p.strip() for p in text.partition("|"))
            if not title or not url.startswith(("https://", "http://", "tg://")) or " " in url:
                await message.answer("قالب درست: عنوان | https://example.com")
                return
            with s.db._get_conn() as c:
                c.execute("INSERT INTO ui_extra (screen, text, kind, value) VALUES (?, ?, 'url', ?)",
                          (arg, title[:64], url))
        s.pending = None
        await message.answer("ذخیره شد ✅ صفحه را دوباره باز کنید.")

    @router.callback_query(lambda c: c.data and c.data.startswith("uie:"), is_owner)
    async def edit(call: CallbackQuery):
        _refresh_menu(s.db)
        _, action, sid, *rest = call.data.split(":")
        if sid not in s.snaps:
            await call.answer("این منو قدیمی است؛ صفحه را دوباره باز کنید.", show_alert=True)
            return
        rows = s.snaps[sid]
        screen = s.screen(sid)
        inline = sid not in s.reply_sids
        if action == "s":
            await call.message.answer("کدام دکمه؟", reply_markup=_screen_kb(s, sid))
        elif action == "d":
            with s.db._get_conn() as c:
                c.execute("DELETE FROM ui_extra WHERE id=?", (int(rest[0]),))
            await call.message.edit_reply_markup(reply_markup=_screen_kb(s, sid))
        elif action == "c":
            s.pending = ("cols", screen)
            await call.message.answer("تعداد دکمه در هر ردیف را بفرستید.\n3 یعنی همه ردیف‌ها سه‌تایی\n3 2 1 یعنی ردیف اول ۳، دوم ۲، بقیه ۱")
        elif action == "z":
            ui.set_layout(s.db, screen, [], "")
            await call.message.answer("چیدمان به حالت اول برگشت ✅")
        elif action == "u":
            s.pending = ("url", screen)
            await call.message.answer("بفرستید: عنوان | لینک")
        elif action == "m":
            choices = [[(t, f"uie:a:{sid}:{n}")] for n, (d, t) in enumerate(list(s.seen.items())[:40])
                       if len(d) <= 64]
            s.pending = None
            s.shortcuts = list(s.seen.items())
            await call.message.answer("میانبر به کدام بخش؟", reply_markup=_kb(choices))
        elif action == "a":
            value, title = s.shortcuts[int(rest[0])]
            with s.db._get_conn() as c:
                c.execute("INSERT INTO ui_extra (screen, text, kind, value) VALUES (?, ?, 'cb', ?)",
                          (screen, title, value))
            await call.message.answer("اضافه شد ✅")
        else:
            i, scope = int(rest[0]), rest[1]
            btn = [b for r in rows for b in r][i]
            key = ui.raw_key(btn)
            if scope == "p":
                key = ui.pattern_key(key)
            rule_key = f"{screen}|{key}"  # تغییر فقط روی همین صفحه
            if action == "b":
                await call.message.edit_text(f"دکمه: {html.escape(btn['text'])}",
                                             reply_markup=_button_kb(sid, i, scope))
            elif action in ("primary", "success", "danger", "none"):
                ui.set_rule(s.db, rule_key, style=action)
            elif action in ("off", "on"):
                ui.set_rule(s.db, rule_key, hidden=int(action == "off"))
            elif action in ("up", "down"):
                rules, extra = ui.load(s.db)
                layout = ui.get_layout(s.db, screen)
                # ترتیب فعلی همه‌ی دکمه‌ها (اصلی + اضافه‌شده)
                all_rows = [list(r) for r in rows] + [
                    [ui.extra_button(e, inline)]
                    for e in extra if e["screen"] == screen]
                order = [ui.raw_key(b) for r in ui.arrange(all_rows, {"order": layout["order"], "cols": ""}) for b in r]
                pos = order.index(ui.raw_key(btn))
                new_pos = max(0, min(len(order) - 1, pos + (-1 if action == "up" else 1)))
                order.insert(new_pos, order.pop(pos))
                ui.set_layout(s.db, screen, order, layout["cols"])
                await call.answer(f"جایگاه {new_pos + 1} از {len(order)}")
                return
            elif action == "name":
                if not inline:
                    await call.answer("متن دکمه‌های پایین صفحه را از پنل مدیریت تغییر دهید.", show_alert=True)
                    return
                if key in ui.VALUE_KEYS:
                    await call.answer("متن این دکمه خودکار از سرویس می‌آید و قابل تغییر نیست.", show_alert=True)
                    return
                s.pending = ("name", rule_key)
                await call.message.answer("متن جدید دکمه را بفرستید:")
            elif action == "reset":
                with s.db._get_conn() as c:
                    c.execute("DELETE FROM ui_rules WHERE key IN (?, ?)", (rule_key, key))
        await call.answer()

    return router


class SlashMiddleware:
    """دستورهای منوی «/» را به متن دکمه‌ی متناظر تبدیل می‌کند."""

    def __init__(self, db):
        self.db = db

    async def __call__(self, handler, event, data):
        text = slash_menu.button_text(self.db, event.text) if event.chat.type == "private" else None
        if text:
            event = event.model_copy(update={"text": text, "entities": None}).as_(data["bot"])
        return await handler(event, data)


def install(bot, dp, db, owner_id, is_main_bot: bool = True) -> None:
    state = _State(db, owner_id)
    state.is_main_bot = is_main_bot
    dp.message.outer_middleware(SlashMiddleware(db))
    bot.session.middleware(OverrideMiddleware(state))
    text_edit.install(bot, dp, db, owner_id)
    dp.include_router(end_watch_admin.create_router(db, owner_id))
    stickers.install(bot, dp, db, owner_id)
    step_back.install(bot, dp, db)
    slim_buttons.install(bot, dp, db, owner_id)
    dp.include_router(first_buy_admin.create_router(db, owner_id))
    dp.include_router(create_router(state))
    dp.include_router(inbound_picker.create_router(db, is_main_bot))
