# -*- coding: utf-8 -*-
"""منطق انتخاب inbound (بدون وابستگی به aiogram)."""
import json


def saved_ids(server: dict) -> list:
    try:
        ids = json.loads(server.get("xui_inbound_ids") or "null")
    except (ValueError, TypeError):
        ids = None
    if ids:
        return [int(i) for i in ids]
    legacy = server.get("xui_inbound_id")
    return [int(legacy)] if legacy else []


def toggled(ids: list, inbound_id: int, single: bool = False) -> list:
    if inbound_id in ids:
        return [i for i in ids if i != inbound_id]
    return [inbound_id] if single else ids + [inbound_id]
