# -*- coding: utf-8 -*-
"""فضای تبلیغاتی مینی‌اپ: ذخیره و اعتبارسنجی (بدون وابستگی به FastAPI)."""
import datetime
import json
import os
import re
import secrets
import threading

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "showcase_media")
KEY = "showcase_items"
MAX_ITEMS = 12
PLACES = ("main", "popup", "ticker")
KINDS = ("video", "image", "text")
TABS = ("store", "wallet", "test", "referral", "support")
LIMITS = {"video": 40 * 1024 * 1024, "image": 8 * 1024 * 1024}
TYPES = {"mp4": "video/mp4", "webm": "video/webm", "jpg": "image/jpeg", "png": "image/png",
         "gif": "image/gif", "webp": "image/webp"}
MEDIA_NAME = re.compile(r"^[a-f0-9]{32}\.(%s)$" % "|".join(TYPES))
_lock = threading.Lock()


STYLE_CHOICES = {
    "font": ("vazir", "lalezar", "marhey", "reem", "rakkas", "ruqaa", "nastaliq"),
    "effect": ("none", "gold", "gradient", "neon", "rainbow", "shine"),
    "anim": ("fade", "zoom", "slide", "wipe", "bounce"),
    "bg": ("emerald", "gold", "purple", "crimson", "ocean", "black", "custom"),
}
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean_style(raw) -> dict:
    """فقط مقدارهای مجاز نگه داشته می‌شوند (این‌ها داخل CSS قرار می‌گیرند)."""
    try:
        data = json.loads(raw or "{}") if isinstance(raw, str) else dict(raw or {})
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    style = {k: data[k] for k, allowed in STYLE_CHOICES.items() if data.get(k) in allowed}
    for k in ("color", "color2", "bgcolor"):
        if isinstance(data.get(k), str) and COLOR.match(data[k]):
            style[k] = data[k]
    try:
        style["size"] = max(16, min(56, int(data["size"])))
    except (KeyError, TypeError, ValueError):
        pass
    return style


class ShowcaseError(ValueError):
    pass


def sniff(head: bytes):
    """پسوند و نوع فایل از روی بایت‌های اول؛ به نام فایل اعتماد نمی‌کنیم."""
    if head[4:8] == b"ftyp":
        return "mp4", "video"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm", "video"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg", "image"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif", "image"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp", "image"
    raise ShowcaseError("فقط ویدیو MP4/WebM یا عکس JPG/PNG/GIF/WebP قبول است.")


def media_dir(tenant: str) -> str:
    return os.path.join(ROOT, str(int(tenant)) if tenant else "main")


def save_media(tenant: str, stream):
    head = stream.read(32)
    ext, kind = sniff(head)
    folder = media_dir(tenant)
    os.makedirs(folder, exist_ok=True)
    name = f"{secrets.token_hex(16)}.{ext}"
    path, size, chunk = os.path.join(folder, name), 0, head
    try:
        with open(path, "wb") as out:
            while chunk:
                size += len(chunk)
                if size > LIMITS[kind]:
                    raise ShowcaseError(f"حجم فایل بیشتر از {LIMITS[kind] // (1024 * 1024)} مگابایت است.")
                out.write(chunk)
                chunk = stream.read(1024 * 1024)
    except BaseException:
        remove_media(tenant, name)
        raise
    return name, kind


def remove_media(tenant: str, name) -> None:
    if name and MEDIA_NAME.match(name):
        try:
            os.remove(os.path.join(media_dir(tenant), name))
        except OSError:
            pass


def load(db) -> list:
    try:
        items = json.loads(db.get_setting(KEY, "[]") or "[]")
    except (TypeError, ValueError):
        return []
    return items if isinstance(items, list) else []


def _write(db, items) -> None:
    db.set_setting(KEY, json.dumps(items, ensure_ascii=False))


def clean(place, kind, title, text, button, link, until) -> dict:
    if place not in PLACES or kind not in KINDS:
        raise ShowcaseError("نوع یا جای تبلیغ نامعتبر است.")
    if place == "ticker":
        kind = "text"
    title, text, button, link, until = (str(v or "").strip() for v in (title, text, button, link, until))
    if kind == "text" and not (title or text):
        raise ShowcaseError("برای تبلیغ متنی، عنوان یا متن بنویسید.")
    if link and link not in TABS and not re.match(r"^https://[^\s\"'<>]+$", link):
        raise ShowcaseError("لینک باید با https:// شروع شود.")
    if until:
        try:
            datetime.date.fromisoformat(until)
        except ValueError:
            raise ShowcaseError("تاریخ پایان نامعتبر است.")
    return {"place": place, "kind": kind, "title": title[:80], "text": text[:600], "button": button[:30],
            "link": link[:500], "until": until}


def add(db, item: dict) -> dict:
    with _lock:
        items = load(db)
        if len(items) >= MAX_ITEMS:
            raise ShowcaseError(f"حداکثر {MAX_ITEMS} تبلیغ؛ اول یکی را حذف کنید.")
        item = dict(item, id=secrets.token_hex(6), active=True, views=0, clicks=0)
        _write(db, items + [item])
        return item


def change(db, item_id: str, action: str):
    """action: toggle | up | delete | view | click. آیتم تغییرکرده یا None."""
    with _lock:
        items = load(db)
        for i, item in enumerate(items):
            if item.get("id") != item_id:
                continue
            if action == "toggle":
                item["active"] = not item.get("active")
            elif action == "up" and i:
                items[i - 1], items[i] = item, items[i - 1]
            elif action == "delete":
                del items[i]
            elif action in ("view", "click"):
                item[action + "s"] = int(item.get(action + "s", 0)) + 1
            _write(db, items)
            return item
    return None


def visible(db, today=None) -> list:
    today = today or datetime.date.today().isoformat()
    return [{k: v for k, v in item.items() if k not in ("views", "clicks", "active")}
            for item in load(db)
            if item.get("active") and (not item.get("until") or item["until"] >= today)]


def parse_range(header: str, size: int):
    """(start, end) برای پخش ویدیو در آیفون؛ None یعنی کل فایل."""
    m = re.match(r"^bytes=(\d*)-(\d*)$", header or "")
    if not m or not any(m.groups()):
        return None
    a, b = m.groups()
    if a:
        start, end = int(a), min(int(b), size - 1) if b else size - 1
    else:
        start, end = max(size - int(b), 0), size - 1
    return (start, end) if 0 <= start <= end < size else None
