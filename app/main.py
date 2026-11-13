"""Staff lookup web app.

Run:  .venv\\Scripts\\python -m app.main      (or scripts/run_server.bat)
Env:  KHO_DB (default data/kho.db), KHO_PHOTOS (default photos), KHO_HOST (default 0.0.0.0), KHO_PORT (default 8000)
"""
import os
import socket
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import api, batch, catalog, db, entry, images, rerender, search, settings, system

HERE = Path(__file__).parent


def _int(s):
    try:
        return int(str(s).replace(".", "").replace(",", "").strip())
    except ValueError:
        return None


def _money(n):
    """1500000 -> '1.500.000' for form fields; None -> ''."""
    return "" if n is None else f"{n:,}".replace(",", ".")


def create_app(db_path=None, photos_root=None):
    db_path = db_path or os.environ.get("KHO_DB", db.DEFAULT_DB)
    photos_root = Path(photos_root or os.environ.get("KHO_PHOTOS", "photos"))
    boot = db.connect(db_path)
    db.migrate(boot)
    boot.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        """A form on another website must not be able to change data here (cross-site request forgery).
        Browsers always send Origin (or Referer) on such a POST; it has to point at this same address."""
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            source = request.headers.get("origin") or request.headers.get("referer")
            if source and urlsplit(source).netloc != request.headers.get("host", ""):
                return PlainTextResponse("Yêu cầu từ trang web khác bị chặn.", status_code=403)
        return await call_next(request)

    @app.exception_handler(OverflowError)
    async def number_too_big(request: Request, exc: OverflowError):
        """A number in the address or form too big for the database (e.g. /p/99999999999999999999): not found, not a 500."""
        return PlainTextResponse("Giá trị quá lớn.", status_code=404 if request.method == "GET" else 422)

    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals["footer"] = lambda: system.footer(db_path)
    templates.env.globals["POSITIONS"] = [("bottom_right", "Dưới phải"), ("bottom_left", "Dưới trái"),
                                          ("top_right", "Trên phải"), ("top_left", "Trên trái")]

    def default_position(conn):
        return conn.execute("SELECT stamp_position FROM collection WHERE code = 'lan'").fetchone()[0]

    def pick(values, i, allowed=images.POSITIONS):
        """The i-th value from a form list if it is one of `allowed`, else None (= use the default)."""
        return values[i] if i < len(values) and values[i] in allowed else None

    LOGO_POSITION_NAMES = [("top_left", "Trên trái"), ("top_center", "Trên giữa"), ("top_right", "Trên phải"),
                           ("bottom_left", "Dưới trái"), ("bottom_center", "Dưới giữa"), ("bottom_right", "Dưới phải")]
    templates.env.globals["LOGO_POSITIONS"] = LOGO_POSITION_NAMES
    templates.env.globals["LOGO_MODES"] = [("none", "Không logo"), ("color", "Logo màu"), ("white", "Logo trắng")]

    def logo_context(conn):
        """For the photo pickers: is there a logo file, and what are the defaults."""
        cfg = settings.logo_config(conn)
        return {"has": images.logo_file(photos_root).is_file(), "mode": cfg["mode"], "position": cfg["position"]}

    def get_conn():
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    @app.get("/healthz")
    def healthz(conn=Depends(get_conn)):
        """For the watchdog: answers only if the web app AND the database both work."""
        conn.execute("SELECT 1 FROM collection LIMIT 1").fetchone()
        return {"ok": True}

    @app.get("/")
    def home(request: Request, q: str = "", style: str = "", flower: str = "", pot: str = "",
             pmin: str = "", pmax: str = "", hidden: str = "", page: int = Query(1, ge=1), conn=Depends(get_conn)):
        items, total = search.search(conn, q=q, style=style, flower=flower, pot_type=pot, price_min=_int(pmin),
                                     price_max=_int(pmax), page=page, show_hidden=bool(hidden))
        params = {"q": q, "style": style, "flower": flower, "pot": pot, "pmin": pmin, "pmax": pmax, "hidden": hidden}
        return templates.TemplateResponse(request, "list.html", {
            "items": items, "total": total, "f": params, "opts": search.filter_options(conn),
            "more": page * search.PAGE_SIZE < total, "next_page": page + 1,
            "active_filters": sum(1 for k, v in params.items() if v and k != "q")})

    @app.get("/p/{product_id}")
    def product(request: Request, product_id: int, conn=Depends(get_conn)):
        p = search.detail(conn, product_id)
        if p is None:
            raise HTTPException(404, "Không tìm thấy sản phẩm")
        return templates.TemplateResponse(request, "detail.html", {"p": p})

    @app.get("/img/{photo_code}")
    def image(photo_code: str, size: str = "full", conn=Depends(get_conn)):
        rel = search.photo_file(conn, photo_code, size)     # checks shareable + hidden, never the original
        path = photos_root / rel if rel else None
        if path is None or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    # --- add a new arrangement ------------------------------------------------

    def render_add(request, conn, form, errors, status=200):
        return templates.TemplateResponse(request, "add.html", {
            "form": form, "errors": errors, "opts": search.filter_options(conn),
            "default_position": default_position(conn), "logo": logo_context(conn)}, status_code=status)

    @app.get("/them")
    def add_form(request: Request, from_: int = Query(0, alias="from"), conn=Depends(get_conn)):
        """Blank form, or prefilled from an existing product ("new version": a changed flower or plant count
        needs a new code, so the old product is copied into a new one)."""
        form = {"style": "", "pot": "", "flowers": [("", "1", "")], "retail": "", "wholesale": "", "note": "", "from_id": 0}
        if from_:
            v = search.edit_view(conn, from_)
            if v is None:
                raise HTTPException(404, "Không tìm thấy sản phẩm")
            form.update(style=v["style"] or "", pot=v["pot_type"], retail=_money(v["retail"]),
                        wholesale=_money(v["wholesale"]), note=v["note"],
                        flowers=[(f["code"], str(f["spikes"]), str(f["plants"])) for f in v["flowers"]],
                        from_id=from_, from_code=v["code"], from_photos=len(v["photos"]),
                        hide_old=True, copy_photos=bool(v["photos"]))
        return render_add(request, conn, form, [])

    @app.get("/them/ma")
    def add_preview(style: str = "", flower_code: list[str] = Query([]), flower_spikes: list[str] = Query([]),
                    flower_plants: list[str] = Query([]), conn=Depends(get_conn)):
        """Code the new arrangement would get now, so staff can check it before saving (a code never changes)."""
        flowers, errors = entry.parse_flowers(flower_code, flower_spikes, flower_plants)
        if not style:
            return {"error": "Chọn kiểu trồng"}
        if errors:
            return {"error": errors[0]}
        try:
            return {"code": db.preview_arrangement_code(conn, flowers, style)}
        except ValueError as e:
            return {"error": str(e)}

    @app.post("/them")
    def add_submit(request: Request, style: str = Form(""), pot_type: str = Form(""),
                   flower_code: list[str] = Form([]), flower_spikes: list[str] = Form([]),
                   flower_plants: list[str] = Form([]), retail_price: str = Form(""),
                   wholesale_price: str = Form(""), note: str = Form(""),
                   photos: list[UploadFile] = File([]), internal: list[int] = Form([]), main: int = Form(0),
                   from_id: int = Form(0), hide_old: str = Form(""), copy_photos: str = Form(""),
                   position: list[str] = Form([]), logo_mode: list[str] = Form([]), logo_pos: list[str] = Form([]),
                   conn=Depends(get_conn)):
        flowers, errors = entry.parse_flowers(flower_code, flower_spikes, flower_plants)
        retail, e1 = entry.parse_int(retail_price, "Giá lẻ")
        wholesale, e2 = entry.parse_int(wholesale_price, "Giá sỉ")
        errors += [e for e in (e1, e2) if e]
        if not style:
            errors.append("Chọn kiểu trồng")
        form = {"style": style, "pot": pot_type, "retail": retail_price, "wholesale": wholesale_price, "note": note,
                "flowers": list(zip(flower_code, flower_spikes, flower_plants)) or [("", "1", "")],
                "from_id": from_id, "hide_old": bool(hide_old), "copy_photos": bool(copy_photos)}
        old = search.edit_view(conn, from_id) if from_id else None
        if old:
            form.update(from_code=old["code"], from_photos=len(old["photos"]))
        with tempfile.TemporaryDirectory() as tmp:
            saved, upload_errors = entry.save_uploads([f for f in photos if f.filename], tmp)
            errors += upload_errors
            if errors:                                       # nothing is created when anything is wrong
                return render_add(request, conn, form, errors, 422)
            try:
                pid, _ = db.create_arrangement(conn, flowers, style, pot_type=pot_type or None, retail_price=retail,
                                               wholesale_price=wholesale, note=note.strip() or None)
            except ValueError as e:                          # tampered values: unknown style or pot type
                return render_add(request, conn, form, [str(e)], 422)
            if old and copy_photos:                          # reuse the old photos: re-stamped with the new code
                for ph in conn.execute("SELECT * FROM photo WHERE product_id = ? ORDER BY photo_no", (from_id,)).fetchall():
                    src = photos_root / ph["original_path"]
                    if src.is_file():
                        images.add_photo(conn, pid, src, photos_root, shareable=ph["shareable"],
                                         postable=ph["postable"], old_filename=ph["old_filename"], note=ph["note"],
                                         stamp_position=ph["stamp_position"], logo=ph["logo"],
                                         logo_position=ph["logo_position"])
            if old and hide_old:
                db.set_hidden(conn, from_id)
            for i in sorted(range(len(saved)), key=lambda i: (i != main, i)):   # chosen main photo becomes _1
                path, name = saved[i]
                flag = 0 if i in internal else None          # None = collection default (sendable and postable)
                images.add_photo(conn, pid, path, photos_root, shareable=flag, postable=flag, old_filename=name,
                                 stamp_position=pick(position, i), logo=pick(logo_mode, i, images.LOGO_MODES),
                                 logo_position=pick(logo_pos, i, images.LOGO_POSITIONS))
        return RedirectResponse(f"/p/{pid}", status_code=303)

    # --- edit an existing product ---------------------------------------------

    def render_edit(request, conn, pid, errors=None, form=None, saved=False, status=200):
        v = search.edit_view(conn, pid)
        if v is None:
            raise HTTPException(404, "Không tìm thấy sản phẩm")
        return templates.TemplateResponse(request, "edit.html", {
            "v": v, "opts": search.filter_options(conn), "errors": errors or [], "saved": saved,
            "default_position": default_position(conn), "logo": logo_context(conn),
            "f": form or {"pot": v["pot_type"], "retail": _money(v["retail"]), "wholesale": _money(v["wholesale"]),
                          "note": v["note"], "hide": v["hidden"]}}, status_code=status)

    @app.get("/p/{pid}/sua")
    def edit_form(request: Request, pid: int, saved: int = 0, conn=Depends(get_conn)):
        return render_edit(request, conn, pid, saved=bool(saved))

    @app.get("/p/{pid}/sua/img/{photo_code}")
    def edit_image(pid: int, photo_code: str, conn=Depends(get_conn)):
        """Thumbnails of ALL photos of this product (internal ones too) for the edit page only."""
        rel = search.photo_file(conn, photo_code, "thumb", product_id=pid)
        if not rel or not (photos_root / rel).is_file():
            raise HTTPException(404)
        return FileResponse(photos_root / rel, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.post("/p/{pid}/sua")
    def edit_submit(request: Request, pid: int, pot_type: str = Form(""), retail_price: str = Form(""),
                    wholesale_price: str = Form(""), note: str = Form(""), hide: str = Form(""),
                    photo_id: list[int] = Form([]), internal: list[int] = Form([]), delete: list[int] = Form([]),
                    main: int = Form(0), photos: list[UploadFile] = File([]), new_internal: list[int] = Form([]),
                    position_existing: list[str] = Form([]), new_position: list[str] = Form([]),
                    logo_existing: list[str] = Form([]), logo_pos_existing: list[str] = Form([]),
                    new_logo: list[str] = Form([]), new_logo_pos: list[str] = Form([]), conn=Depends(get_conn)):
        if search.edit_view(conn, pid) is None:
            raise HTTPException(404, "Không tìm thấy sản phẩm")
        retail, e1 = entry.parse_int(retail_price, "Giá lẻ")
        wholesale, e2 = entry.parse_int(wholesale_price, "Giá sỉ")
        errors = [e for e in (e1, e2) if e]
        form = {"pot": pot_type, "retail": retail_price, "wholesale": wholesale_price, "note": note, "hide": bool(hide)}
        with tempfile.TemporaryDirectory() as tmp:
            saved, upload_errors = entry.save_uploads([f for f in photos if f.filename], tmp)
            errors += upload_errors
            if errors:                                       # nothing is changed when anything is wrong
                return render_edit(request, conn, pid, errors, form, status=422)
            try:
                db.update_product(conn, pid, pot_type=pot_type or None, retail_price=retail, wholesale_price=wholesale,
                                  note=note.strip() or None, hidden=bool(hide))
            except ValueError as e:
                return render_edit(request, conn, pid, [str(e)], form, status=422)
            mine = {r[0] for r in conn.execute("SELECT id FROM photo WHERE product_id = ?", (pid,))}
            for ph in photo_id:
                if ph in mine and ph not in delete:
                    images.set_internal(conn, ph, ph in internal)
            for i, ph in enumerate(photo_id):                # other corner / logo choice: redraw from the original
                if ph in mine and ph not in delete:
                    images.restyle(conn, photos_root, ph, stamp_position=pick(position_existing, i),
                                   logo=pick(logo_existing, i, images.LOGO_MODES),
                                   logo_position=pick(logo_pos_existing, i, images.LOGO_POSITIONS))
            for ph in delete:
                if ph in mine:
                    images.delete_photo(conn, photos_root, ph)
            if main in mine and main not in delete:
                images.make_main(conn, photos_root, main)
            for i, (path, name) in enumerate(saved):
                flag = 0 if i in new_internal else None
                images.add_photo(conn, pid, path, photos_root, shareable=flag, postable=flag, old_filename=name,
                                 stamp_position=pick(new_position, i), logo=pick(new_logo, i, images.LOGO_MODES),
                                 logo_position=pick(new_logo_pos, i, images.LOGO_POSITIONS))
        return RedirectResponse(f"/p/{pid}/sua?saved=1", status_code=303)

    # --- duplicate check while photos are being chosen --------------------------

    @app.post("/anh/kiem-tra")
    def check_photo(photo: UploadFile = File(...), conn=Depends(get_conn)):
        """Is this picture already in the library? Called by the form for each chosen photo (nothing is stored)."""
        with tempfile.TemporaryDirectory() as tmp:
            saved, errors = entry.save_uploads([photo], tmp)
            if errors:
                return {"error": errors[0]}
            sha, ph = images.fingerprint(saved[0][0])
        return {"matches": images.find_duplicates(conn, sha, ph)}

    # --- lookup lists (kiểu trồng, loại chậu) -------------------------------------

    def render_catalog(request, conn, errors=None, saved=False, typed=None, status=200):
        sections = [{"kind": k, "title": v[0], "hint": v[2], "rows": catalog.listing(conn, k)} for k, v in catalog.KINDS.items()]
        return templates.TemplateResponse(request, "catalog.html", {
            "sections": sections, "errors": errors or {}, "saved": saved, "typed": typed or {}}, status_code=status)

    @app.get("/danh-muc")
    def catalog_page(request: Request, saved: str = "", conn=Depends(get_conn)):
        return render_catalog(request, conn, saved=saved)

    @app.post("/danh-muc")
    def catalog_save(request: Request, kind: str = Form(...), code: list[str] = Form([]), name: list[str] = Form([]),
                     active: list[str] = Form([]), new_code: str = Form(""), new_name: str = Form(""),
                     conn=Depends(get_conn)):
        if kind not in catalog.KINDS:
            raise HTTPException(404)
        errors = catalog.save(conn, kind, [(c, n, c in active) for c, n in zip(code, name)], new_code, new_name)
        if errors:
            return render_catalog(request, conn, {kind: errors}, typed={kind: (new_code, new_name)}, status=422)
        return RedirectResponse(f"/danh-muc?saved={kind}", status_code=303)

    # --- send several products at once ("Gửi loạt") -----------------------------

    @app.get("/gui-loat")
    def batch_page(request: Request, ids: str = "", anh: str = "chinh", conn=Depends(get_conn)):
        all_photos = anh == "tat-ca"
        show_wholesale = conn.execute("SELECT price_visibility FROM collection WHERE code = 'lan'").fetchone()[0] == "all"
        items, skipped = batch.collect(conn, batch.parse_ids(ids), all_photos=all_photos, show_wholesale=show_wholesale)
        return templates.TemplateResponse(request, "batch.html", {
            "items": items, "skipped": len(skipped), "text": batch.combined_text(items), "all_photos": all_photos,
            "ids": ",".join(str(it["id"]) for it in items),
            "photo_codes": [p["code"] for it in items for p in it["photos"]]})

    @app.get("/gui-loat/zip")
    def batch_zip(ids: str = "", anh: str = "chinh", conn=Depends(get_conn)):
        items, _ = batch.collect(conn, batch.parse_ids(ids), all_photos=anh == "tat-ca")
        if not items:
            raise HTTPException(404, "Chưa chọn mẫu nào")
        return Response(batch.zip_bytes(items, photos_root), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{batch.zip_name()}"'})

    # --- logo on the sendable picture ----------------------------------------------

    def render_logo(request, conn, *, errors=None, saved="", status=200):
        has = images.logo_file(photos_root).is_file()
        size = version = None
        if has:
            f = images.logo_file(photos_root)
            version = f.stat().st_mtime_ns
            from PIL import Image
            with Image.open(f) as im:
                size = im.size
        return templates.TemplateResponse(request, "logo.html", {
            "has_logo": has, "logo_size": size, "logo_version": version, "cfg": settings.logo_config(conn),
            "logo_positions": LOGO_POSITION_NAMES, "errors": errors or [], "saved": saved}, status_code=status)

    @app.get("/cau-hinh-anh")
    def logo_page(request: Request, saved: str = "", conn=Depends(get_conn)):
        return render_logo(request, conn, saved=saved)

    @app.get("/cau-hinh-anh/logo.png")
    def logo_png():
        f = images.logo_file(photos_root)
        if not f.is_file():
            raise HTTPException(404)
        return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.post("/cau-hinh-anh/logo")
    def logo_upload(request: Request, logo: UploadFile = File(...), conn=Depends(get_conn)):
        with tempfile.TemporaryDirectory() as tmp:
            saved, errors = entry.save_uploads([logo], tmp)
            if not errors:
                try:
                    images.save_logo(photos_root, saved[0][0])
                except ValueError as e:
                    errors = [str(e)]
        if errors:
            return render_logo(request, conn, errors=errors, status=422)
        return RedirectResponse("/cau-hinh-anh?saved=logo", status_code=303)

    @app.post("/cau-hinh-anh/logo/xoa")
    def logo_delete():
        images.remove_logo(photos_root)
        return RedirectResponse("/cau-hinh-anh?saved=removed", status_code=303)

    @app.post("/cau-hinh-anh/luu")
    def logo_save(request: Request, mode: str = Form(""), position: str = Form(""), width: str = Form(""),
                  opacity: str = Form(""), conn=Depends(get_conn)):
        errors = settings.save_logo_config(conn, mode, position, width, opacity)
        if errors:
            return render_logo(request, conn, errors=errors, status=422)
        return RedirectResponse("/cau-hinh-anh?saved=config", status_code=303)

    @app.get("/cau-hinh-anh/xem-truoc")
    def logo_preview(mode: str = "color", position: str = "top_left", width: int = 22, opacity: int = 90,
                     conn=Depends(get_conn)):
        """The sample photo drawn with the values in the form (nothing is saved)."""
        from io import BytesIO
        from PIL import Image
        row = conn.execute(
            "SELECT ph.original_path FROM photo ph JOIN product p ON p.id = ph.product_id"
            " JOIN collection c ON c.id = p.collection_id WHERE p.hidden = 0 AND COALESCE(ph.shareable, c.default_shareable) = 1"
            " ORDER BY ph.id DESC LIMIT 1").fetchone()
        base = None
        if row and (photos_root / row[0]).is_file():
            with Image.open(photos_root / row[0]) as im:
                im.load()
                base = images.resize_long_edge(images.normalize(im), 800)
        if base is None:                                       # no photo yet: a plain gradient to judge size and place
            base = Image.linear_gradient("L").resize((600, 800)).convert("RGB")
        rules = conn.execute("SELECT * FROM collection WHERE code = 'lan'").fetchone()
        spec = None
        if mode in ("color", "white") and position in images.LOGO_POSITIONS:
            image = images._load_logo(photos_root)
            if image is not None:
                spec = {"image": image, "mode": mode, "position": position, "width_pct": min(60, max(5, width)),
                        "opacity": min(100, max(10, opacity))}
        out = images._compose(base, "V3-45-TC-01", rules, None, spec)
        buf = BytesIO()
        out.save(buf, "JPEG", quality=85)
        return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.post("/cau-hinh-anh/ap-dung")
    def logo_apply():
        rerender.start(db_path, photos_root)
        return RedirectResponse("/cau-hinh-anh?saved=applying#jobstate", status_code=303)

    @app.get("/cau-hinh-anh/tien-do")
    def logo_progress():
        return rerender.status()

    # --- API settings page ---------------------------------------------------------

    def render_api(request, conn, *, new_token=None, new_token_name="", errors=None, saved="", template=None, status=200):
        port = os.environ.get("KHO_PORT", "8000")
        sample = conn.execute("SELECT id FROM product WHERE hidden = 0 ORDER BY id DESC LIMIT 1").fetchone()
        tpl = template if template is not None else settings.get(conn, "caption_template")
        preview = ""
        if sample:
            f = search.facts(conn, [sample[0]])[sample[0]]
            preview = settings.caption(tpl, search.caption_values(f))
        return templates.TemplateResponse(request, "api.html", {
            "keys": api.list_keys(conn), "scopes": api.SCOPES, "endpoints": api.ENDPOINTS,
            "new_token": new_token, "new_token_name": new_token_name, "errors": errors or [], "saved": saved,
            "template": tpl, "fields": settings.FIELDS, "preview": preview,
            "base_here": str(request.base_url).rstrip("/"), "base_lan": f"http://{lan_ip()}:{port}"}, status_code=status)

    @app.get("/cau-hinh-api")
    def api_page(request: Request, saved: str = "", conn=Depends(get_conn)):
        return render_api(request, conn, saved=saved)

    @app.post("/cau-hinh-api/khoa")
    def api_create(request: Request, name: str = Form(""), scope: list[str] = Form([]), conn=Depends(get_conn)):
        try:
            _, token = api.create_key(conn, name, scope)
        except ValueError as e:
            return render_api(request, conn, errors=[str(e)], status=422)
        return render_api(request, conn, new_token=token, new_token_name=name.strip())   # shown once, not redirected

    @app.post("/cau-hinh-api/khoa/{key_id}")
    def api_update(request: Request, key_id: int, name: str = Form(""), scope: list[str] = Form([]),
                   active: str = Form(""), conn=Depends(get_conn)):
        try:
            api.update_key(conn, key_id, name, scope, bool(active))
        except ValueError as e:
            return render_api(request, conn, errors=[str(e)], status=422)
        return RedirectResponse(f"/cau-hinh-api?saved=key{key_id}#key{key_id}", status_code=303)

    @app.post("/cau-hinh-api/khoa/{key_id}/doi")
    def api_regenerate(request: Request, key_id: int, conn=Depends(get_conn)):
        try:
            token = api.regenerate(conn, key_id)
        except ValueError as e:
            return render_api(request, conn, errors=[str(e)], status=404)
        name = next((k["name"] for k in api.list_keys(conn) if k["id"] == key_id), "")
        return render_api(request, conn, new_token=token, new_token_name=name)

    @app.post("/cau-hinh-api/khoa/{key_id}/xoa")
    def api_delete(key_id: int, conn=Depends(get_conn)):
        api.delete_key(conn, key_id)
        return RedirectResponse("/cau-hinh-api?saved=deleted", status_code=303)

    @app.post("/cau-hinh-api/mau-mo-ta")
    def api_template(request: Request, template: str = Form(""), conn=Depends(get_conn)):
        template = template.replace("\r\n", "\n")
        error = settings.check_template(template)
        if error:
            return render_api(request, conn, errors=[error], template=template, status=422)
        settings.put(conn, "caption_template", template)
        return RedirectResponse("/cau-hinh-api?saved=template#mau-mo-ta", status_code=303)

    api.register(app, get_conn, photos_root)

    # --- system page and the staff guide ------------------------------------------

    @app.get("/he-thong")
    def system_page(request: Request):
        address = f"http://{lan_ip()}:{os.environ.get('KHO_PORT', '8000')}"
        return templates.TemplateResponse(request, "system.html", {"s": system.collect(db_path, photos_root, address)})

    @app.get("/huong-dan")
    def guide(request: Request):
        import markdown
        f = HERE.parent / "docs" / "huong-dan-nhan-vien.md"
        if not f.is_file():
            raise HTTPException(404, "Chưa có hướng dẫn")
        return templates.TemplateResponse(request, "guide.html", {
            "html": markdown.markdown(f.read_text(encoding="utf-8"), extensions=["extra"])})

    return app


def lan_ip():
    """This machine's address on the local network (what staff type on their phones)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))     # UDP connect sends nothing; it only picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    import uvicorn
    host, port = os.environ.get("KHO_HOST", "0.0.0.0"), int(os.environ.get("KHO_PORT", "8000"))
    print(f"Kho ảnh chậu lan: http://{lan_ip()}:{port}  (trên máy này: http://localhost:{port})", flush=True)
    uvicorn.run(create_app(), host=host, port=port, access_log=False)
