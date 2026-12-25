# -*- coding: utf-8 -*-
"""انتخاب inbound پیش‌فرض سرور (3X-UI / Alireza) از داخل ربات: /inbounds یا دکمه‌ی صفحه‌ی سرور."""
import html
import json
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from panel_providers import INBOUND_SELECT_PANEL_TYPES, SINGLE_INBOUND_PANEL_TYPES, get_provider
from inbound_choice import saved_ids, toggled

log = logging.getLogger("inbound_picker")


def _btn(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)


def create_router(db, is_main_bot: bool = True) -> Router:
    router = Router(name="inbound_picker")

    def allowed(event) -> bool:
        return bool(db.is_full_access_bot(is_main_bot) and db.is_senior_admin(event.from_user.id))

    def server_list():
        rows = [[_btn(f"🖥 {s['name']}", f"inb:s:{s['id']}")]
                for s in db.get_panel_servers() if s["panel_type"] in INBOUND_SELECT_PANEL_TYPES]
        return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None

    async def screen(server_id: int):
        """(متن، کیبورد) فهرست زنده‌ی inbound های پنل."""
        server = db.get_panel_server(server_id)
        if not server or server["panel_type"] not in INBOUND_SELECT_PANEL_TYPES:
            return "سرور پیدا نشد.", None
        live = await get_provider(server).list_inbounds()
        chosen = saved_ids(dict(server))
        rows = [[_btn(f"{'✅' if ib['id'] in chosen else '⬜️'} #{ib['id']} {ib['remark'] or ib['protocol']}:{ib['port']}",
                      f"inb:t:{server_id}:{ib['id']}")] for ib in live]
        gone = [i for i in chosen if i not in {ib["id"] for ib in live}]
        rows += [[_btn(f"🗑 #{i} (روی پنل نیست)", f"inb:t:{server_id}:{i}")] for i in gone]
        rows.append([_btn("🔄 بروزرسانی", f"inb:s:{server_id}")])
        text = (f"اینباندهای پیش‌فرض سرور «{html.escape(server['name'])}»\n"
                "برای اضافه یا حذف کردن بزنید. کانفیگ تست و محصولِ بدون مقصد روی موارد ✅ ساخته می‌شود.")
        if not server["xui_sub_base_url"]:
            text += "\n\n⚠️ آدرس Subscription این سرور هنوز تنظیم نشده است."
        return text, InlineKeyboardMarkup(inline_keyboard=rows)

    @router.message(Command("inbounds"), allowed)
    async def inbounds_cmd(message: Message):
        markup = server_list()
        await message.answer("کدام سرور؟" if markup else "سرور 3X-UI یا Alireza ثبت نشده است.", reply_markup=markup)

    @router.callback_query(F.data.startswith("inb:"), allowed)
    async def inbounds_cb(call: CallbackQuery):
        _, action, server_id, *rest = call.data.split(":")
        server_id = int(server_id)
        await call.answer()
        try:
            if action == "t":
                server = db.get_panel_server(server_id)
                ids = toggled(saved_ids(dict(server)), int(rest[0]),
                              single=server["panel_type"] in SINGLE_INBOUND_PANEL_TYPES)
                db.update_panel_server(server_id, xui_inbound_ids=json.dumps(ids), xui_inbound_id=0)
            text, markup = await screen(server_id)
        except Exception as e:
            log.warning("خواندن inbound ها ناموفق بود.", exc_info=True)
            await call.message.answer(f"⛔️ خواندن اینباندها از پنل ناموفق بود: {html.escape(str(e)[:300])}")
            return
        if action == "t":
            await call.message.edit_text(text, reply_markup=markup)
        else:
            await call.message.answer(text, reply_markup=markup)

    return router
