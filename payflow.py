# -*- coding: utf-8 -*-
"""چیدن دکمه‌های روش پرداخت روی خودِ پیش‌فاکتور."""


def _with_data(button, data: str, style=None):
    update = {"callback_data": data}
    if style and not button.style:
        update["style"] = style
    return button.model_copy(update=update)


def method_rows(pay_rows: list, product_id: int, quantity: int, wallet_button=None) -> list:
    """دکمه‌های pay_* کیبورد پرداخت → buy_start:پلن:تعداد:روش، دوتا در هر ردیف."""
    buttons = [b for row in pay_rows for b in row if str(b.callback_data or "").startswith("pay_")]
    custom_layout = any(len(row) > 1 for row in pay_rows)

    def convert(b):
        green = "success" if b.callback_data in ("pay_card2card", "pay_card_auto") else None
        return _with_data(b, f"buy_start:{product_id}:{quantity}:{b.callback_data}", green)

    if custom_layout:  # چیدمان دلخواه مالک حفظ می‌شود
        rows = [[convert(b) for b in row if str(b.callback_data or "").startswith("pay_")] for row in pay_rows]
        rows = [r for r in rows if r]
        if wallet_button:
            rows.insert(0, [wallet_button])
        return rows
    flat = ([wallet_button] if wallet_button else []) + [convert(b) for b in buttons]
    return [flat[i:i + 2] for i in range(0, len(flat), 2)]


def replace_continue(rows: list, new_rows: list) -> list:
    """ردیف «ادامه و ارسال رسید» با روش‌های پرداخت جایگزین می‌شود."""
    if not new_rows:
        return rows
    out = []
    for row in rows:
        if any(str(b.callback_data or "").startswith("buy_start:") for b in row):
            out.extend(new_rows)
        else:
            out.append(row)
    return out
