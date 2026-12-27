# -*- coding: utf-8 -*-
"""مسیرهای فضای تبلیغاتی مینی‌اپ."""
import os

from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

import showcase_store as store


def register(app, get_tenant, require_admin, get_user):
    @app.get("/api/showcase")
    def showcase_list(auth=Depends(get_user)):
        _, db, _tenant = auth
        return store.visible(db)

    @app.post("/api/showcase/{item_id}/{kind}")
    def showcase_hit(item_id: str, kind: str, auth=Depends(get_user)):
        _, db, _tenant = auth
        if kind in ("view", "click"):
            store.change(db, item_id, kind)
        return {"ok": True}

    # بدون هدر احراز هویت، چون تگ video هدر نمی‌فرستد؛ نام فایل تصادفی است
    @app.get("/showcase-media/{name}")
    def showcase_media(name: str, request: Request, tenant=Depends(get_tenant)):
        path = os.path.join(store.media_dir(tenant.tenant_id), name)
        if not store.MEDIA_NAME.match(name) or not os.path.isfile(path):
            raise HTTPException(status_code=404)
        mime = store.TYPES[name.rsplit(".", 1)[1]]
        headers = {"Cache-Control": "public, max-age=604800", "Accept-Ranges": "bytes",
                   "X-Content-Type-Options": "nosniff", "Content-Encoding": "identity"}
        size = os.path.getsize(path)
        part = store.parse_range(request.headers.get("range"), size)
        if not part:
            return FileResponse(path, media_type=mime, headers=headers)
        start, end = part
        end = min(end, start + 2 * 1024 * 1024 - 1)
        with open(path, "rb") as f:
            f.seek(start)
            data = f.read(end - start + 1)
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        return Response(data, status_code=206, media_type=mime, headers=headers)

    @app.get("/api/admin/showcase")
    def showcase_admin_list(auth=Depends(require_admin)):
        _, db, _tenant = auth
        return store.load(db)

    @app.post("/api/admin/showcase")
    def showcase_admin_add(place: str = Form(...), kind: str = Form(...), title: str = Form(""),
                           text: str = Form(""), button: str = Form(""), link: str = Form(""),
                           until: str = Form(""), style: str = Form(""), media: UploadFile = File(None),
                           auth=Depends(require_admin)):
        _, db, tenant = auth
        name = None
        try:
            if place != "ticker" and kind != "text":
                if media is None:
                    raise store.ShowcaseError("فایل ویدیو یا عکس را انتخاب کنید.")
                name, kind = store.save_media(tenant.tenant_id, media.file)
            item = store.clean(place, kind, title, text, button, link, until)
            item["style"] = store.clean_style(style)
            if name:
                item["media"] = name
            return store.add(db, item)
        except store.ShowcaseError as e:
            store.remove_media(tenant.tenant_id, name)
            raise HTTPException(status_code=400, detail=str(e))

    @app.post("/api/admin/showcase/{item_id}/{action}")
    def showcase_admin_change(item_id: str, action: str, auth=Depends(require_admin)):
        _, db, tenant = auth
        if action not in ("toggle", "up", "delete"):
            raise HTTPException(status_code=404)
        item = store.change(db, item_id, action)
        if item and action == "delete":
            store.remove_media(tenant.tenant_id, item.get("media"))
        return {"ok": bool(item)}
