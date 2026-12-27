# -*- coding: utf-8 -*-
"""متن پیش‌فاکتور (HTML تلگرام): مبلغ اصلی خط‌خورده، مبلغ قابل پرداخت و تخفیف‌ها."""
import html
import re

_HTML_TAG = re.compile(r"</?(b|i|u|s|code|pre|a|tg-emoji|tg-spoiler|blockquote)\b")
_MD = re.compile(r"`([^`\n]+)`|\*([^*\n]+)\*|_([^_\n]+)_(?!\w)|\[([^\]\n]+)\]\((https?://[^)\s]+|tg://[^)\s]+)\)")


def md_to_html(text: str) -> str:
    """متن تنظیم‌شده با Markdown قدیمی تلگرام → HTML (بدون تگ تودرتو)."""
    text, out, last = str(text or ""), [], 0
    for m in _MD.finditer(text):
        out.append(html.escape(text[last:m.start()], quote=False))
        code, bold, italic, label, url = m.groups()
        if code:
            out.append(f"<code>{html.escape(code, quote=False)}</code>")
        elif bold:
            out.append(f"<b>{html.escape(bold, quote=False)}</b>")
        elif italic:
            out.append(f"<i>{html.escape(italic, quote=False)}</i>")
        else:
            out.append(f'<a href="{html.escape(url)}">{html.escape(label, quote=False)}</a>')
        last = m.end()
    out.append(html.escape(text[last:], quote=False))
    return "".join(out)


def discount_lines(tier_info: dict, quantity: int, code_amount: int = 0, code: str = "") -> list:
    lines = []
    if tier_info and tier_info.get("amount", 0) > 0:
        if tier_info.get("first_buy"):
            one = " (روی یک عدد)" if quantity > 1 else ""
            lines.append(f"🎁 <b>{tier_info['percent']}٪ تخفیف ویژه اولین خرید</b>{one}")
        else:
            lines.append(f"{tier_info['icon']} <b>{tier_info['percent']}٪ تخفیف سطح "
                         f"{html.escape(str(tier_info['title']))}</b>")
    if code_amount > 0:
        label = f" «{html.escape(str(code))}»" if code else ""
        lines.append(f"🎟 کد تخفیف{label}: {code_amount:,} تومان")
    return lines


def build(name: str, description: str, specs: list, quantity: int, original: int, payable: int,
          discounts: list = (), wallet_used: int = 0) -> str:
    """payable مبلغی است که باید پرداخت شود (بعد از تخفیف‌ها و کسر کیف پول)."""
    out = [f"📦 پلن انتخابی: <b>{html.escape(str(name))}</b>"]
    description = (description or "").strip()
    if description and description != "---":
        if not _HTML_TAG.search(description):
            description = html.escape(description, quote=False)
        out.append(description if "<blockquote" in description else f"<blockquote>{description}</blockquote>")
    out += list(specs)
    if quantity > 1:
        out.append(f"🔢 تعداد: {quantity} عدد")
    out.append("")
    saved = original - payable - wallet_used
    if saved > 0:
        out.append(f"💰 مبلغ اصلی: <s>{original:,}</s> تومان")
    else:
        out.append(f"💰 مبلغ: {original:,} تومان")
    if wallet_used > 0:
        out.append(f"👛 از کیف پول: {wallet_used:,} تومان")
    if saved > 0 or wallet_used > 0:
        out.append(f"💵 <b>مبلغ قابل پرداخت: {payable:,} تومان</b>")
    out += list(discounts)
    if saved > 0:
        out.append(f"🎉 سود شما از این خرید: <b>{saved:,} تومان</b>")
    return "\n".join(out)
