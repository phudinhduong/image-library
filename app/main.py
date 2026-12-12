"""Staff lookup web app.

Run:  .venv\\Scripts\\python -m app.main      (or scripts/run_server.bat)
Env:  KHO_DB (default data/kho.db), KHO_PHOTOS (default photos), KHO_HOST (default 0.0.0.0), KHO_PORT (default 8000)
"""
import ipaddress
import mimetypes
import os
import socket
import tempfile
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import api, auth, batch, catalog, db, entry, images, layout, loose, pricing, quick, recode, rerender, search, settings, system

HERE = Path(__file__).parent
mimetypes.add_type("font/woff2", ".woff2")                 # Windows may not know it; the self-hosted font needs the right type
# /bang columns: (key, title, sortable, shown at first)
TABLE_COLS = [("code", "Mã", True, True), ("thumb", "Ảnh", False, False), ("flower", "Hoa", True, True), ("color", "Màu", True, True), ("plants", "Số cây", True, True),
              ("spikes", "Số vòi", True, False), ("style", "Kiểu trồng", True, True), ("pot", "Loại chậu", True, True),
              ("maker", "Thợ làm", True, True), ("ref", "Giá hoa tham khảo", False, True), ("pot_price", "Giá chậu", True, True), ("ref_total", "Giá chậu hoa tham khảo", False, True),
              ("photos", "Số ảnh", True, True), ("tags", "Thẻ", False, False), ("note", "Ghi chú", False, True),
              ("created", "Ngày tạo", True, True), ("updated", "Ngày sửa", True, False), ("hidden", "Trạng thái", True, False)]


# lookup page: the active filters shown as removable chips, in this order
FILTER_TITLES = [("style", "Kiểu"), ("flower", "Hoa"), ("color", "Màu"), ("pot", "Chậu"), ("maker", "Thợ"), ("tag", "Thẻ"),
                 ("pmin", "Giá từ"), ("pmax", "Giá đến"), ("plants", "Số cây"), ("spikes", "Số vòi"), ("hidden", "Cả mẫu đã ẩn")]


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
    auth.ensure_default_users(boot)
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

    TAILSCALE = ipaddress.ip_network("100.64.0.0/10")

    @app.middleware("http")
    async def tailscale_api_only(request: Request, call_next):
        """Devices reaching us over Tailscale (the AI) may use only the API and /healthz, never the staff pages."""
        try:
            remote = ipaddress.ip_address(request.client.host) if request.client else None
        except ValueError:
            remote = None
        path = request.url.path
        if remote and remote in TAILSCALE and not (path.startswith("/api/v1/") or path == "/healthz"):
            return PlainTextResponse("Chỉ được dùng API qua Tailscale.", status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def login_gate(request: Request, call_next):
        """Every page needs a login; the admin pages (auth.ADMIN_PATHS) need the admin role. request.state.user = the account."""
        path = request.url.path
        request.state.user = None
        if not path.startswith(("/static/", "/api/v1/")):
            conn = db.connect(db_path)
            try:
                request.state.user = auth.current_user(conn, request)
            finally:
                conn.close()
        user = request.state.user
        if auth.is_public(path):
            return await call_next(request)
        if user is None:
            if request.method == "GET":
                return RedirectResponse("/dang-nhap?" + urlencode({"next": path}), status_code=303)
            return PlainTextResponse("Cần đăng nhập.", status_code=401)
        if auth.is_admin_path(path) and not auth.is_admin(user):
            if request.method == "GET":
                return error_page(request, 403, "Trang này chỉ dành cho admin.")
            return PlainTextResponse("Chỉ admin được làm việc này.", status_code=403)
        return await call_next(request)

    def error_page(request, status, message):
        return templates.TemplateResponse(request, "error.html", {
            "title": "Không tìm thấy trang" if status == 404 else "Có lỗi xảy ra", "message": message}, status_code=status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api/") or "text/html" not in request.headers.get("accept", ""):
            return await http_exception_handler(request, exc)         # API and scripts keep JSON
        text = "Địa chỉ này không có trang nào." if exc.status_code == 404 and exc.detail == "Not Found" else exc.detail
        return error_page(request, exc.status_code, text)

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Internal Server Error"}, status_code=500)
        return error_page(request, 500, "Máy chủ gặp lỗi. Thử lại; nếu vẫn lỗi, báo cho chủ cửa hàng.")

    @app.exception_handler(OverflowError)
    async def number_too_big(request: Request, exc: OverflowError):
        """A number in the address or form too big for the database (e.g. /p/99999999999999999999): not found, not a 500."""
        return PlainTextResponse("Giá trị quá lớn.", status_code=404 if request.method == "GET" else 422)

    class FreshStatic(StaticFiles):                          # revalidate every time (ETag -> 304): an upgrade must not leave old JS/CSS in a phone's cache
        async def get_response(self, path, scope):
            r = await super().get_response(path, scope)
            r.headers["Cache-Control"] = "no-cache"
            return r

    app.mount("/static", FreshStatic(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals["footer"] = lambda: system.footer(db_path)
    templates.env.globals["LOG_LABELS"] = {"pot_type": "Loại chậu", "pot_price": "Giá chậu", "retail": "Giá lẻ (cũ)", "wholesale": "Giá sỉ (cũ)", "note": "Ghi chú", "photo_layout": "Logo và mã trên ảnh",
                                           "hidden": "Ẩn (1 = ẩn)", "maker": "Thợ làm", "tags": "Thẻ", "delete_photo": "Xóa ảnh", "add_photo": "Thêm ảnh"}
    templates.env.globals["POSITIONS"] = [("bottom_right", "Dưới phải"), ("bottom_left", "Dưới trái"),
                                          ("top_right", "Trên phải"), ("top_left", "Trên trái")]

    def default_position(conn):
        return layout.defaults(conn)["corner"]

    def pick(values, i, allowed=images.POSITIONS):
        """The i-th value from a form list if it is one of `allowed`, else None (= use the default)."""
        return values[i] if i < len(values) and values[i] in allowed else None

    LOGO_POSITION_NAMES = [("top_left", "Trên trái"), ("top_center", "Trên giữa"), ("top_right", "Trên phải"),
                           ("bottom_left", "Dưới trái"), ("bottom_center", "Dưới giữa"), ("bottom_right", "Dưới phải")]
    templates.env.globals["LOGO_POSITIONS"] = LOGO_POSITION_NAMES
    templates.env.globals["LOGO_MODES"] = [("none", "Không logo"), ("color", "Logo màu"), ("white", "Logo trắng")]

    def logo_context(conn):
        """For the photo pickers: is there a logo file, and what are the defaults."""
        cfg = layout.defaults(conn)
        return {"has": images.logo_file(photos_root).is_file(), "mode": cfg["mode"], "position": cfg["position"]}

    def get_conn():
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    def safe_next(n):
        return n if n.startswith("/") and not n.startswith(("//", "/\\")) else "/"

    def render_login(request, next, error="", username="", status=200):
        return templates.TemplateResponse(request, "login.html", {
            "next": safe_next(next), "error": error, "username": username, "has_logo": images.logo_file(photos_root).is_file(),
            "logged_out": request.query_params.get("ra") == "1"}, status_code=status)

    @app.get("/dang-nhap")
    def login_form(request: Request, next: str = "/"):
        if request.state.user:                               # already logged in: go straight on
            return RedirectResponse(safe_next(next), status_code=303)
        return render_login(request, next)

    @app.post("/dang-nhap")
    def login(request: Request, username: str = Form(""), password: str = Form(""), next: str = Form("/"), conn=Depends(get_conn)):
        if not username.strip() or not password:
            return render_login(request, next, "Nhập tên đăng nhập và mật khẩu.", username, status=422)
        user, error = auth.login(conn, username, password)
        if error:
            return render_login(request, next, error, username, status=401)
        go = "/doi-mat-khau?mac-dinh=1" if auth.uses_default_password(user, password) else safe_next(next)
        r = RedirectResponse(go, status_code=303)
        r.set_cookie(auth.COOKIE, auth.make_cookie(conn, user), max_age=auth.DAYS * 86400, httponly=True, samesite="lax")
        return r

    @app.post("/dang-xuat")
    def logout():
        r = RedirectResponse("/dang-nhap?ra=1", status_code=303)
        r.delete_cookie(auth.COOKIE)
        return r

    def me(request):
        return request.state.user

    def is_admin(request):
        return auth.is_admin(request.state.user)

    def who(request):
        """(device address, account name) written to the change log."""
        return (request.client.host if request.client else None), request.state.user["username"]

    # --- accounts (admin) and own password ---------------------------------------------

    def render_accounts(request, conn, errors=None, saved="", form=None, status=200):
        users = [dict(r) for r in conn.execute("SELECT * FROM app_user ORDER BY role, username")]
        return templates.TemplateResponse(request, "accounts.html", {
            "users": users, "errors": errors or [], "saved": saved, "form": form or {}}, status_code=status)

    @app.get("/tai-khoan")
    def accounts_page(request: Request, saved: str = "", conn=Depends(get_conn)):
        return render_accounts(request, conn, saved=saved)

    @app.post("/tai-khoan/them")
    def account_add(request: Request, username: str = Form(""), display_name: str = Form(""), password: str = Form(""),
                    role: str = Form("staff"), conn=Depends(get_conn)):
        error = auth.create_user(conn, username, display_name, password, role)
        if error:
            return render_accounts(request, conn, [error], form={"username": username, "display_name": display_name, "role": role}, status=422)
        return RedirectResponse("/tai-khoan?saved=added", status_code=303)

    @app.post("/tai-khoan/{user_id}")
    def account_update(request: Request, user_id: int, display_name: str = Form(""), role: str = Form("staff"),
                       active: str = Form(""), password: str = Form(""), conn=Depends(get_conn)):
        if password and (error := auth.check_new_password(password)):
            return render_accounts(request, conn, [error], status=422)
        if user_id == me(request)["id"] and not active:
            return render_accounts(request, conn, ["Không tự khóa tài khoản của mình"], status=422)
        error = auth.update_user(conn, user_id, role=role, active=bool(active), display_name=display_name)
        if error:
            return render_accounts(request, conn, [error], status=422)
        if password:
            auth.set_password(conn, user_id, password)
        r = RedirectResponse("/tai-khoan?saved=updated", status_code=303)
        if user_id == me(request)["id"]:                     # own role / password changed: the old cookie is void, keep this login
            r.set_cookie(auth.COOKIE, auth.make_cookie(conn, conn.execute("SELECT * FROM app_user WHERE id = ?", (user_id,)).fetchone()),
                         max_age=auth.DAYS * 86400, httponly=True, samesite="lax")
        return r

    @app.get("/doi-mat-khau")
    def password_form(request: Request, saved: str = ""):
        return templates.TemplateResponse(request, "password.html", {"errors": [], "saved": saved,
                                                                     "default_pw": request.query_params.get("mac-dinh") == "1"})

    @app.post("/doi-mat-khau")
    def password_change(request: Request, old: str = Form(""), new: str = Form(""), again: str = Form(""), conn=Depends(get_conn)):
        u = me(request)
        error = (auth.check_new_password(new) or ("Hai lần nhập mật khẩu mới không giống nhau" if new != again else None)
                 or (None if auth.login(conn, u["username"], old)[0] else "Mật khẩu cũ không đúng"))
        if error:
            return templates.TemplateResponse(request, "password.html", {"errors": [error], "saved": ""}, status_code=422)
        auth.set_password(conn, u["id"], new)
        r = RedirectResponse("/doi-mat-khau?saved=1", status_code=303)
        r.set_cookie(auth.COOKIE, auth.make_cookie(conn, conn.execute("SELECT * FROM app_user WHERE id = ?", (u["id"],)).fetchone()),
                     max_age=auth.DAYS * 86400, httponly=True, samesite="lax")
        return r

    # --- price formula (admin) ----------------------------------------------------------

    def render_formula(request, conn, formula, error=None, saved=False, status=200):
        rows = []
        for r in conn.execute("SELECT id FROM product WHERE hidden = 0 ORDER BY id DESC LIMIT 6"):
            f = search.facts(conn, [r[0]])[r[0]]
            rr = f["row"]
            rows.append({"code": rr["code"], "style": rr["style_name"] or "", "pot_price": rr["pot_price"],
                         "style_price": rr["style_price"], "plants": f["plants"], "spikes": f["spikes"],
                         "result": f["ref_price"], "flower": f["flower_price"]})
        return templates.TemplateResponse(request, "formula.html", {
            "formula": formula, "error": error, "saved": saved, "rows": rows, "vars": pricing.VARS, "money": pricing.money,
            "styles": [dict(x) for x in conn.execute("SELECT code, name, price FROM category WHERE kind = 'style' AND active = 1 ORDER BY sort_order")]},
            status_code=status)

    @app.get("/cong-thuc-gia")
    def formula_page(request: Request, saved: int = 0, conn=Depends(get_conn)):
        return render_formula(request, conn, pricing.formula(conn), saved=bool(saved))

    @app.post("/cong-thuc-gia")
    def formula_save(request: Request, formula: str = Form(""), save: str = Form(""), conn=Depends(get_conn)):
        formula = formula.strip()
        error = pricing.check(formula)
        if error:
            return render_formula(request, conn, formula, error, status=422)
        if not save:                                          # "Xem thử": show the result, change nothing
            return render_formula(request, conn, formula)
        settings.put(conn, "price_formula", formula)
        return RedirectResponse("/cong-thuc-gia?saved=1", status_code=303)

    @app.get("/healthz")
    def healthz(conn=Depends(get_conn)):
        """For the watchdog: answers only if the web app AND the database both work."""
        conn.execute("SELECT 1 FROM collection LIMIT 1").fetchone()
        return {"ok": True}

    @app.get("/")
    def home(request: Request, q: str = "", style: str = "", flower: str = "", pot: str = "",
             pmin: str = "", pmax: str = "", hidden: str = "", sort: str = "", tag: str = "",
             plants: str = "", spikes: str = "", maker: str = "", color: str = "", page: int = Query(1, ge=1), conn=Depends(get_conn)):
        items, total = search.search(conn, q=q, style=style, flower=flower, pot_type=pot, price_min=_int(pmin),
                                     price_max=_int(pmax), page=page, show_hidden=bool(hidden), sort=sort, tag=tag,
                                     plants=_int(plants), spikes=_int(spikes), maker=maker, color=color)
        params = {"q": q, "style": style, "flower": flower, "pot": pot, "pmin": pmin, "pmax": pmax, "hidden": hidden,
                  "tag": tag, "plants": plants, "spikes": spikes, "maker": maker, "color": color}
        opts = search.filter_options(conn)
        names = {"style": dict(opts["styles"]), "pot": dict(opts["pot_types"]), "maker": dict(opts["makers"]), "tag": dict(opts["tags"])}
        chips = [{"key": k, "text": title if k == "hidden" else f"{title}: {names.get(k, {}).get(params[k], params[k])}",
                  "url": str(request.url.remove_query_params([k, "page"]))}
                 for k, title in FILTER_TITLES if params[k]]
        return templates.TemplateResponse(request, "list.html", {
            "items": items, "total": total, "f": params, "opts": opts, "chips": chips,
            "more": page * search.PAGE_SIZE < total, "next_page": page + 1,
            "sort": sort, "active_filters": len(chips)})

    @app.get("/p/{product_id}")
    def product(request: Request, product_id: int, moi: int = 0, conn=Depends(get_conn)):
        p = search.detail(conn, product_id)
        if p is None:
            raise HTTPException(404, "Không tìm thấy sản phẩm")
        return templates.TemplateResponse(request, "detail.html", {"p": p, "new": bool(moi), "admin": is_admin(request)})

    # --- hide, show and delete a product (admin) ----------------------------------------------

    def admin_product(request, conn, pid):
        if not is_admin(request):
            raise HTTPException(403, "Chỉ admin được ẩn, hiện hoặc xóa mẫu")
        v = search.edit_view(conn, pid)
        if v is None:
            raise HTTPException(404, "Không tìm thấy sản phẩm")
        return v

    @app.post("/p/{pid}/an")
    def hide_product(request: Request, pid: int, conn=Depends(get_conn)):
        v = admin_product(request, conn, pid)
        if not v["hidden"]:
            db.set_hidden(conn, pid)
            db.log_change(conn, pid, "hidden", 0, 1, *who(request))
        return RedirectResponse(f"/p/{pid}/sua?saved=1", status_code=303)

    @app.post("/p/{pid}/hien")
    def show_product(request: Request, pid: int, conn=Depends(get_conn)):
        v = admin_product(request, conn, pid)
        if v["hidden"]:
            db.set_hidden(conn, pid, False)
            db.log_change(conn, pid, "hidden", 1, 0, *who(request))
        return RedirectResponse(f"/p/{pid}", status_code=303)

    @app.post("/p/{pid}/xoa")
    def delete_product(request: Request, pid: int, conn=Depends(get_conn)):
        v = admin_product(request, conn, pid)
        try:
            images.delete_product(conn, photos_root, pid)
        except ValueError as e:
            return render_edit(request, conn, pid, [str(e)], status=409)
        return RedirectResponse(f"/?hidden=1&deleted={v['code']}", status_code=303)

    @app.get("/img/{photo_code}")
    def image(photo_code: str, size: str = "full", conn=Depends(get_conn)):
        rel = search.photo_file(conn, photo_code, size)     # checks shareable + hidden, never the original
        path = photos_root / rel if rel else None
        if path is None or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})   # always revalidate (ETag -> 304): photos change when main/corner/logo change

    # --- add a new arrangement ------------------------------------------------

    def render_add(request, conn, form, errors, status=200, kept=None):
        return templates.TemplateResponse(request, "add.html", {
            "form": form, "errors": errors, "kept": kept or [], "opts": search.filter_options(conn),
            "default_position": default_position(conn), "logo": logo_context(conn)}, status_code=status)

    @app.get("/them")
    def add_form(request: Request, from_: int = Query(0, alias="from"), same: int = 0, conn=Depends(get_conn)):
        """Blank form, or prefilled from an existing product ("new version": a changed flower or plant count
        needs a new code, so the old product is copied into a new one)."""
        form = {"style": "", "pot": "", "maker": "", "flowers": [("", "1", "")], "pot_price": "", "note": "", "from_id": 0}
        if from_:
            v = search.edit_view(conn, from_)
            if v is None:
                raise HTTPException(404, "Không tìm thấy sản phẩm")
            form.update(style=v["style"] or "", pot=v["pot_type"], maker=v["maker"], pot_price=_money(v["pot_price"]), note=v["note"], extras=v["extras"],
                        flowers=[(f["code"], str(f["spikes"]), str(f["plants"])) for f in v["flowers"]],
                        from_id=from_, from_code=v["code"], from_photos=len(v["photos"]),
                        hide_old=not same, copy_photos=bool(v["photos"]) and not same)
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

    @app.post("/them/doc-nhanh")
    def quick_read(request: Request, text: str = Form(""), conn=Depends(get_conn)):
        """The quick-entry line read into form values (nothing is saved)."""
        return quick.parse(conn, text, allow_price=is_admin(request))

    stash = photos_root / "_tmp"                             # photos uploaded while choosing, not saved yet
    entry.stash_sweep(stash)

    def kept_photos(tokens, names, internal, position, logo_mode, logo_pos, main=-1):
        """What the form needs to show the already uploaded photos again after an error (nothing is lost)."""
        out = []
        for i, t in enumerate(tokens):
            if entry.stash_get(stash, t):
                at = lambda lst: lst[i] if i < len(lst) else ""
                out.append({"token": t, "name": Path(at(names)).name, "internal": i in internal, "position": at(position),
                            "logo": at(logo_mode), "logo_pos": at(logo_pos), "main": i == main})
        return out

    @app.post("/anh/tam")
    def stash_photo(photo: UploadFile = File(...), conn=Depends(get_conn)):
        """Keep a chosen photo on the server right away and say whether a similar one is already in the library."""
        with tempfile.TemporaryDirectory() as tmp:
            token, path, error = entry.stash_put(photo, stash, tmp)
            if error:
                return {"error": error}
            sha, ph = images.fingerprint(path)
        return {"token": token, "matches": images.find_duplicates(conn, sha, ph)}

    @app.get("/anh/tam/{token}")
    def stash_preview(token: str):
        path = entry.stash_get(stash, token)
        if path is None:
            raise HTTPException(404, "Ảnh đã hết hạn")
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @app.post("/them")
    def add_submit(request: Request, style: str = Form(""), pot_type: str = Form(""), maker: str = Form(""),
                   flower_code: list[str] = Form([]), flower_spikes: list[str] = Form([]),
                   flower_plants: list[str] = Form([]), pot_price: str = Form(""), note: str = Form(""), extra: list[str] = Form([]),
                   photos: list[UploadFile] = File([]), internal: list[int] = Form([]), main: int = Form(0),
                   from_id: int = Form(0), hide_old: str = Form(""), copy_photos: str = Form(""),
                   position: list[str] = Form([]), logo_mode: list[str] = Form([]), logo_pos: list[str] = Form([]),
                   photo_token: list[str] = Form([]), photo_name: list[str] = Form([]), conn=Depends(get_conn)):
        flowers, errors = entry.parse_flowers(flower_code, flower_spikes, flower_plants)
        if not is_admin(request):                            # only the admin types prices
            pot_price = ""
        pot, e1 = entry.parse_int(pot_price, "Giá chậu")
        errors += [e for e in (e1,) if e]
        if not style:
            errors.append("Chọn kiểu trồng")
        form = {"style": style, "pot": pot_type, "maker": maker, "pot_price": pot_price, "note": note, "extras": extra,
                "flowers": list(zip(flower_code, flower_spikes, flower_plants)) or [("", "1", "")],
                "from_id": from_id, "hide_old": bool(hide_old), "copy_photos": bool(copy_photos)}
        old = search.edit_view(conn, from_id) if from_id else None
        if old:
            form.update(from_code=old["code"], from_photos=len(old["photos"]))
        with tempfile.TemporaryDirectory() as tmp:
            saved, upload_errors = entry.collect_photos(photos, photo_token, photo_name, tmp, stash)
            errors += upload_errors
            kept = kept_photos(photo_token, photo_name, internal, position, logo_mode, logo_pos, main)
            if errors:                                       # nothing is created when anything is wrong
                return render_add(request, conn, form, errors, 422, kept)
            try:
                pid, _ = db.create_arrangement(conn, flowers, style, pot_type=pot_type or None, pot_price=pot,
                                               note=note.strip() or None, maker=maker or None, extras=extra)
            except ValueError as e:                          # tampered values: unknown style or pot type
                return render_add(request, conn, form, [str(e)], 422, kept)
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
                db.log_change(conn, from_id, "hidden", 0, 1, *who(request))
            for i in sorted(range(len(saved)), key=lambda i: (i != main, i)):   # chosen main photo becomes _1
                path, name = saved[i]
                flag = 0 if i in internal else None          # None = collection default (sendable and postable)
                images.add_photo(conn, pid, path, photos_root, shareable=flag, postable=flag, old_filename=name,
                                 stamp_position=pick(position, i), logo=pick(logo_mode, i, images.LOGO_MODES),
                                 logo_position=pick(logo_pos, i, images.LOGO_POSITIONS))
        entry.stash_drop(stash, photo_token)
        return RedirectResponse(f"/p/{pid}?moi=1", status_code=303)

    # --- edit an existing product ---------------------------------------------

    def render_edit(request, conn, pid, errors=None, form=None, saved=False, status=200, kept=None):
        v = search.edit_view(conn, pid)
        if v is None:
            raise HTTPException(404, "Không tìm thấy sản phẩm")
        return templates.TemplateResponse(request, "edit.html", {
            "v": v, "opts": search.filter_options(conn), "errors": errors or [], "saved": saved, "kept": kept or [],
            "default_position": default_position(conn), "logo": logo_context(conn),
            "admin": is_admin(request), "history": db.change_history(conn, pid),
            "f": form or {"pot": v["pot_type"], "maker": v["maker"], "pot_price": _money(v["pot_price"]),
                          "note": v["note"], "hide": v["hidden"]}}, status_code=status)

    @app.get("/p/{pid}/sua")
    def edit_form(request: Request, pid: int, saved: int = 0, conn=Depends(get_conn)):
        return render_edit(request, conn, pid, saved=bool(saved))

    # --- logo and code of ONE photo: its own layout (drag them anywhere) -----------------------

    def own_photo(conn, pid, photo_code):
        row = conn.execute("SELECT ph.id, ph.photo_code, ph.layout, ph.manual_stamp, ph.width_px, ph.height_px, p.code AS product_code"
                           " FROM photo ph JOIN product p ON p.id = ph.product_id WHERE p.id = ? AND ph.photo_code = ?",
                           (pid, photo_code)).fetchone()
        if row is None:
            raise HTTPException(404, "Không tìm thấy ảnh")
        return row

    @app.get("/p/{pid}/anh/{photo_code}/logo-ma")
    def photo_layout_page(request: Request, pid: int, photo_code: str, conn=Depends(get_conn)):
        import json
        ph = own_photo(conn, pid, photo_code)
        shop = layout.load(conn)
        has = images.logo_file(photos_root).is_file()
        return templates.TemplateResponse(request, "photo_layout.html", {
            "ph": ph, "pid": pid, "own": bool(ph["layout"]), "layout": layout.clean(json.loads(ph["layout"]))[0] if ph["layout"] else shop,
            "layout_default": shop, "has_logo": has, "per_photo": True,
            "save_url": f"/p/{pid}/anh/{photo_code}/luu", "preview_url": f"/p/{pid}/anh/{photo_code}/xem-truoc",
            "sample_url": f"/p/{pid}/anh/{photo_code}/nen.jpg", "sample_code": ph["product_code"],
            "back_url": f"/p/{pid}/sua" + ("?embed=1" if request.query_params.get("embed") else ""),
            "editor_title": "Bố cục riêng cho ảnh này",
            "editor_hint": "Kéo logo và mã tới chỗ hợp với ảnh này (ví dụ tránh che bông hoa). Chỉ ảnh này đổi, các ảnh khác giữ nguyên.",
            "logo_version": images.logo_file(photos_root).stat().st_mtime_ns if has else None,
            "aspect": f"{ph['width_px'] or 2} / {ph['height_px'] or 3}"})

    @app.get("/p/{pid}/anh/{photo_code}/nen.jpg")
    def photo_layout_base(pid: int, photo_code: str, conn=Depends(get_conn)):
        """The photo alone (no logo, no code): the editor lays its draggable blocks over it."""
        return jpeg(images.photo_base(conn, photos_root, own_photo(conn, pid, photo_code)["id"]))

    @app.get("/p/{pid}/anh/{photo_code}/xem-truoc")
    def photo_layout_preview(pid: int, photo_code: str, l: str = "", conn=Depends(get_conn)):
        """This photo drawn for real with the layout in `l` (JSON; nothing is saved)."""
        import json
        ph = own_photo(conn, pid, photo_code)
        try:
            lay, errors = layout.clean(json.loads(l)) if l else (layout.load(conn), [])
        except ValueError:
            lay, errors = layout.load(conn), []
        if errors:
            raise HTTPException(422, "; ".join(errors))
        rules = conn.execute("SELECT * FROM collection WHERE code = 'lan'").fetchone()
        out = images._compose(images.photo_base(conn, photos_root, ph["id"]), ph["product_code"], rules,
                              {"layout": lay, "logo": images._load_logo(photos_root), "mode": None, "slot": None, "corner": None})
        return jpeg(out)

    @app.post("/p/{pid}/anh/{photo_code}/luu")
    async def photo_layout_save(request: Request, pid: int, photo_code: str, conn=Depends(get_conn)):
        ph = own_photo(conn, pid, photo_code)
        try:
            raw = await request.json()
        except ValueError:
            return JSONResponse({"errors": ["Dữ liệu gửi lên không đọc được"]}, status_code=422)
        try:
            images.set_layout(conn, photos_root, ph["id"], raw)
        except ValueError as e:
            return JSONResponse({"errors": [str(e)]}, status_code=422)
        db.log_change(conn, pid, "photo_layout", None, photo_code, *who(request))
        return {"ok": True}

    @app.post("/p/{pid}/anh/{photo_code}/mac-dinh")
    def photo_layout_reset(request: Request, pid: int, photo_code: str, conn=Depends(get_conn)):
        ph = own_photo(conn, pid, photo_code)
        try:
            images.set_layout(conn, photos_root, ph["id"], None)
        except ValueError as e:
            return JSONResponse({"errors": [str(e)]}, status_code=422)
        db.log_change(conn, pid, "photo_layout", photo_code, None, *who(request))
        return {"ok": True}

    @app.get("/p/{pid}/sua/img/{photo_code}")
    def edit_image(pid: int, photo_code: str, size: str = "thumb", conn=Depends(get_conn)):
        """Thumbnails (or size=full) of ALL photos of this product (internal ones too) for the edit page only."""
        rel = search.photo_file(conn, photo_code, "full" if size == "full" else "thumb", product_id=pid)
        if not rel or not (photos_root / rel).is_file():
            raise HTTPException(404)
        return FileResponse(photos_root / rel, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.post("/p/{pid}/kieu")
    def edit_style(request: Request, pid: int, style: str = Form(""), extra: list[str] = Form([]), conn=Depends(get_conn)):
        """Change the planting style (the code changes with it) and/or the ticked price adjustments of a product."""
        v = search.edit_view(conn, pid)
        if v is None:
            raise HTTPException(404, "Không tìm thấy sản phẩm")
        ip = who(request)
        try:
            new_code = recode.change_style(conn, photos_root, pid, style) if style and style != v["style"] else None
        except (ValueError, OSError) as e:
            return render_edit(request, conn, pid, [str(e)], status=422)
        active = {c for c, _ in search.filter_options(conn)["extras"]}
        extra = [c for c in extra if c in active] + [c for c in v["extras"] if c not in active]      # a hidden adjustment already on the product stays
        if sorted(extra) != sorted(v["extras"]):
            with db.transaction(conn):
                db.set_extras(conn, pid, extra)
                conn.execute("UPDATE product SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (pid,))
            db.log_change(conn, pid, "extras", ", ".join(v["extras"]), ", ".join(extra), *ip)
        if new_code:
            db.log_change(conn, pid, "style", f"{v['style']} ({v['code']})", f"{style} ({new_code})", *ip)
        return RedirectResponse(f"/p/{pid}/sua?saved=1" + ("&embed=1" if request.query_params.get("embed") else ""), status_code=303)

    @app.post("/p/{pid}/sua")
    def edit_submit(request: Request, pid: int, pot_type: str = Form(""), maker: str = Form(""), pot_price: str = Form(""),
                    note: str = Form(""), hide: str = Form(""), version: str = Form(""),
                    tag: list[str] = Form([]), new_tag: str = Form(""), photo_id: list[int] = Form([]), internal: list[int] = Form([]), delete: list[int] = Form([]),
                    main: int = Form(0), photos: list[UploadFile] = File([]), new_internal: list[int] = Form([]),
                    position_existing: list[str] = Form([]), new_position: list[str] = Form([]),
                    logo_existing: list[str] = Form([]), logo_pos_existing: list[str] = Form([]),
                    new_logo: list[str] = Form([]), new_logo_pos: list[str] = Form([]),
                    photo_token: list[str] = Form([]), photo_name: list[str] = Form([]), conn=Depends(get_conn)):
        v = search.edit_view(conn, pid)
        if v is None:
            raise HTTPException(404, "Không tìm thấy sản phẩm")
        kept = kept_photos(photo_token, photo_name, new_internal, new_position, new_logo, new_logo_pos)
        if version != v["version"]:                          # someone saved after this page was opened: show theirs, change nothing
            return render_edit(request, conn, pid, ["Mẫu vừa được người khác sửa. Đã hiện giá trị mới nhất, hãy kiểm tra rồi lưu lại."],
                               status=409, kept=kept)
        admin = is_admin(request)                            # only the admin hides a product, deletes photos or changes the pot price
        ip = who(request)
        hidden = bool(hide) if admin else v["hidden"]
        delete = delete if admin else []
        if admin:
            pot, e1 = entry.parse_int(pot_price, "Giá chậu")
        else:
            pot, e1 = v["pot_price"], None
            pot_price = _money(pot)
        errors = [e for e in (e1,) if e]
        form = {"pot": pot_type, "maker": maker, "pot_price": pot_price, "note": note, "hide": hidden}
        with tempfile.TemporaryDirectory() as tmp:
            saved, upload_errors = entry.collect_photos(photos, photo_token, photo_name, tmp, stash)
            errors += upload_errors
            if errors:                                       # nothing is changed when anything is wrong
                return render_edit(request, conn, pid, errors, form, status=422, kept=kept)
            try:
                db.update_product(conn, pid, pot_type=pot_type or None, pot_price=pot,
                                  note=note.strip() or None, hidden=hidden, maker=maker or None)
            except ValueError as e:
                return render_edit(request, conn, pid, [str(e)], form, status=422, kept=kept)
            old = {"pot_type": v["pot_type"], "maker": v["maker"], "pot_price": v["pot_price"], "note": v["note"],
                   "hidden": int(v["hidden"])}
            new = {"pot_type": pot_type, "maker": maker, "pot_price": pot, "note": note.strip(), "hidden": int(hidden)}
            for k in new:
                if new[k] != old[k]:
                    db.log_change(conn, pid, k, old[k], new[k], *ip)
            old_tags, new_tags = db.set_tags(conn, pid, tag, new_tag)
            if old_tags != new_tags:
                db.log_change(conn, pid, "tags", ", ".join(old_tags), ", ".join(new_tags), *ip)
            problems = []                                    # a photo that fails must not stop the rest (price etc. are already saved)

            def attempt(label, fn, *a, **kw):
                try:
                    fn(*a, **kw)
                    return True
                except Exception as e:
                    problems.append(f"{label}: {e}")
                    return False
            mine = {r[0]: r[1] for r in conn.execute("SELECT id, photo_code FROM photo WHERE product_id = ?", (pid,))}
            for ph in photo_id:
                if ph in mine and ph not in delete:
                    attempt(mine[ph], images.set_internal, conn, ph, ph in internal)
            for i, ph in enumerate(photo_id):                # other corner / logo choice: redraw from the original
                if ph in mine and ph not in delete:
                    attempt(mine[ph], images.restyle, conn, photos_root, ph, stamp_position=pick(position_existing, i),
                            logo=pick(logo_existing, i, images.LOGO_MODES),
                            logo_position=pick(logo_pos_existing, i, images.LOGO_POSITIONS))
            for ph in delete:
                if ph in mine and attempt(mine[ph], images.delete_photo, conn, photos_root, ph):
                    db.log_change(conn, pid, "delete_photo", mine[ph], None, *ip)
            if main in mine and main not in delete:
                attempt(mine[main], images.make_main, conn, photos_root, main)
            for i, (path, name) in enumerate(saved):
                flag = 0 if i in new_internal else None
                if attempt(name, images.add_photo, conn, pid, path, photos_root, shareable=flag, postable=flag, old_filename=name,
                           stamp_position=pick(new_position, i), logo=pick(new_logo, i, images.LOGO_MODES),
                           logo_position=pick(new_logo_pos, i, images.LOGO_POSITIONS)):
                    db.log_change(conn, pid, "add_photo", None, name, *ip)
        entry.stash_drop(stash, photo_token)
        if problems:
            return render_edit(request, conn, pid, ["Đã lưu phần còn lại, nhưng có ảnh chưa xử lý được:"] + problems)
        return RedirectResponse(f"/p/{pid}/sua?saved=1" + ("&embed=1" if request.query_params.get("embed") else ""), status_code=303)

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
        sections = [{"kind": k, "title": v[0], "hint": v[2], "rows": catalog.listing(conn, k),
                     "name_label": catalog.name_label(k), "max_code": catalog.max_code(k)} for k, v in catalog.KINDS.items()]
        return templates.TemplateResponse(request, "catalog.html", {
            "sections": sections, "errors": errors or {}, "saved": saved, "typed": typed or {}}, status_code=status)

    @app.get("/danh-muc")
    def catalog_page(request: Request, saved: str = "", conn=Depends(get_conn)):
        return render_catalog(request, conn, saved=saved)

    @app.post("/danh-muc")
    def catalog_save(request: Request, kind: str = Form(...), code: list[str] = Form([]), name: list[str] = Form([]),
                     active: list[str] = Form([]), price: list[str] = Form([]), new_code: str = Form(""), new_name: str = Form(""),
                     new_price: str = Form(""), factor: list[str] = Form([]), new_factor: str = Form(""), conn=Depends(get_conn)):
        if kind not in catalog.KINDS:
            raise HTTPException(404)
        prices = dict(zip(code, price)) if kind in catalog.PRICED and len(price) == len(code) else None
        errors = catalog.save(conn, kind, [(c, n, c in active) for c, n in zip(code, name)], new_code, new_name,
                              prices=prices, new_price=new_price,
                              factors=dict(zip(code, factor)) if kind == "extra" and len(factor) == len(code) else None, new_factor=new_factor)
        if errors:
            return render_catalog(request, conn, {kind: errors}, typed={kind: (new_code, new_name, new_price, new_factor)}, status=422)
        return RedirectResponse(f"/danh-muc?saved={kind}", status_code=303)

    # --- trash, bulk prices, CSV (owner pages) ----------------------------------------

    def render_trash(request, errors=None, saved="", n=0, status=200):
        return templates.TemplateResponse(request, "trash.html", {
            "items": images.trash_list(photos_root), "errors": errors or [], "saved": saved, "n": n,
            "days": images.TRASH_DAYS}, status_code=status)

    @app.get("/thung-rac")
    def trash_page(request: Request, saved: str = "", n: int = 0):
        return render_trash(request, saved=saved, n=n)

    @app.get("/thung-rac/img/{name}")
    def trash_image(name: str):
        f = images.trash_thumb(photos_root, name)
        if f is None:
            raise HTTPException(404)
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.get("/thung-rac/anh/{name}")
    def trash_full(name: str):
        f = images.trash_photo(photos_root, name)
        if f is None:
            raise HTTPException(404)
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.post("/thung-rac/khoi-phuc")
    def trash_restore(request: Request, name: list[str] = Form([]), conn=Depends(get_conn)):
        """Restore one or several trashed photos; the ones that fail are reported, the rest are restored anyway."""
        ok, errors = 0, []
        for n in name or [""]:
            try:
                (loose.restore if loose.is_trash_name(n) else images.restore_from_trash)(conn, photos_root, n)
                ok += 1
            except ValueError as e:
                errors.append(str(e))
        if errors:
            return render_trash(request, errors, saved="restored" if ok else "", n=ok, status=422)
        return RedirectResponse(f"/thung-rac?saved=restored&n={ok}", status_code=303)

    @app.post("/thung-rac/don")
    def trash_purge():
        return RedirectResponse(f"/thung-rac?saved=purged&n={images.purge_trash(photos_root)}", status_code=303)

    def price_rows(conn, ids, change=None):
        """Visible products with their pot price; `change` = function(old) -> new adds the new price."""
        out = []
        for i, f in search.facts(conn, batch.parse_ids(ids)).items():
            r = f["row"]
            if r["hidden"]:
                continue
            old = r["pot_price"]
            new = change(old) if change else old
            out.append({"id": i, "code": r["code"], "old": old, "old_s": pricing.money(old), "new": new,
                        "new_s": pricing.money(new) if new != old else ""})
        return out

    def render_bulk(request, conn, ids, *, mode="set", value="", errors=None, change=None, done=0, status=200):
        rows = price_rows(conn, ids, change)
        return templates.TemplateResponse(request, "bulk_price.html", {
            "rows": rows, "ids": ",".join(str(r["id"]) for r in rows), "mode": mode, "value": value,
            "errors": errors or [], "preview": change is not None and not errors, "done": done}, status_code=status)

    @app.get("/gia-hang-loat")
    def bulk_form(request: Request, ids: str = "", done: int = 0, conn=Depends(get_conn)):
        return render_bulk(request, conn, ids, done=done)

    @app.post("/gia-hang-loat")
    def bulk_apply(request: Request, ids: str = Form(""), mode: str = Form("set"), value: str = Form(""),
                   confirm: str = Form(""), conn=Depends(get_conn)):
        errors = []
        fn = None
        if mode == "pct":
            try:
                pct = float(value.strip().replace(",", "."))
                if not -100 <= pct <= 1000:                  # also rejects nan
                    raise ValueError
            except ValueError:
                errors.append("Phần trăm phải là số từ -100 đến 1000")
            else:
                fn = lambda old: None if old is None else min(entry.MAX_MONEY, max(0, round(old * (1 + pct / 100) / 1000) * 1000))
        else:
            new, e = entry.parse_int(value, "Giá mới")
            if e or new is None:
                errors.append(e or "Nhập giá mới")
            fn = lambda old, new=new: new
        if errors:
            return render_bulk(request, conn, ids, mode=mode, value=value, errors=errors, status=422)
        if not confirm:
            return render_bulk(request, conn, ids, mode=mode, value=value, change=fn)
        done = 0
        for r in price_rows(conn, ids, fn):
            if r["new"] != r["old"]:
                conn.execute("UPDATE product SET pot_price = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (r["new"], r["id"]))
                db.log_change(conn, r["id"], "pot_price", r["old"], r["new"], *who(request))
                done += 1
        return RedirectResponse(f"/gia-hang-loat?ids={ids}&done={done}", status_code=303)

    def table_query(params):
        """The /bang filters from a query string: (filters for search.table, sort, echo of the raw values for the form)."""
        g = lambda k: params.get(k, "").strip()
        sort = g("sort") if g("sort").lstrip("-") in search.TABLE_SORTS else "-created"
        raw = {k: g(k) for k in ("q", "style", "flower", "pot", "maker", "color", "tag", "pmin", "pmax", "plants", "spikes",
                                 "dfrom", "dto", "photo", "status")}
        filters = dict(q=raw["q"], style=raw["style"], flower=raw["flower"], pot_type=raw["pot"], maker=raw["maker"],
                       color=raw["color"], tag=raw["tag"], price_min=_int(raw["pmin"]), price_max=_int(raw["pmax"]),
                       plants=_int(raw["plants"]), spikes=_int(raw["spikes"]), created_from=raw["dfrom"], created_to=raw["dto"],
                       photo=raw["photo"], status=raw["status"] if raw["status"] in ("hidden", "all") else "")
        return filters, sort, raw

    def local_date(utc_text):
        """'2026-11-18 03:20:00' (UTC) -> '18/11/2026' on this PC's clock."""
        from datetime import datetime, timezone
        if not utc_text:
            return ""
        return datetime.fromisoformat(utc_text).replace(tzinfo=timezone.utc).astimezone().strftime("%d/%m/%Y")

    @app.get("/bang")
    def table_page(request: Request, conn=Depends(get_conn)):
        filters, sort, raw = table_query(request.query_params)
        try:
            page = max(int(request.query_params.get("page", "1")), 1)
        except ValueError:
            page = 1
        rows, total, plants = search.table(conn, sort=sort, page=page, **filters)
        admin = is_admin(request)
        keep = {k: v for k, v in raw.items() if v}                         # the filters, for the sort links and paging
        link = lambda **kw: "/bang?" + urlencode({**keep, "sort": sort, **kw})
        return templates.TemplateResponse(request, "table.html", {
            "rows": rows, "total": total, "plants": plants, "f": raw, "sort": sort, "page": page, "admin": admin,
            "opts": search.filter_options(conn), "pages": max(1, -(-total // search.TABLE_PAGE)),
            "sort_link": lambda col: link(sort=("-" + col) if sort == col else col, page=1),
            "page_link": lambda n: link(page=n), "csv_link": "/xuat-csv?" + urlencode({**keep, "sort": sort}),
            "active_filters": sum(1 for k, v in raw.items() if v and k != "q"), "local_date": local_date, "money": pricing.money,
            "cols": TABLE_COLS})

    @app.post("/bang/sua")
    def table_edit(request: Request, pid: int = Form(...), field: str = Form(...), value: str = Form(""), conn=Depends(get_conn)):
        """One cell of /bang saved on the spot: pot price (admin only) or note. Logged like the edit page."""
        if field not in ("pot_price", "note") or (field == "pot_price" and not is_admin(request)):
            return JSONResponse({"error": "Không sửa được cột này"}, status_code=403)
        v = search.edit_view(conn, pid)
        if v is None or v["hidden"]:
            return JSONResponse({"error": "Không tìm thấy mẫu đang bán"}, status_code=404)
        if field == "note":
            new, err = (value.strip() or None), None
            if new and len(new) > 2000:
                new, err = None, "Ghi chú quá dài"
        else:
            new, err = entry.parse_int(value, "Giá chậu")
        if err:
            return JSONResponse({"error": err}, status_code=422)
        if (new or "") != (v[field] or ""):                  # edit_view gives "" for an empty note
            conn.execute(f"UPDATE product SET {field} = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (new, pid))
            db.log_change(conn, pid, field, v[field], new, *who(request))
        return {"value": new}

    @app.get("/xuat-csv")
    def export_csv(request: Request, conn=Depends(get_conn)):
        """Every row matching the same filters as /bang (no filter = every product on sale)."""
        import csv
        import io
        from datetime import date
        filters, sort, _ = table_query(request.query_params)
        rows, _, _ = search.table(conn, sort=sort, page_size=None, **filters)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Mã", "Tên", "Hoa", "Màu", "Số cây", "Số vòi", "Kiểu trồng", "Loại chậu", "Thợ làm",
                    "Số ảnh", "Thẻ", "Ghi chú", "Ngày tạo", "Trạng thái"])
        for r in rows:
            w.writerow([r["code"], r["name"], ", ".join(f"{t} x{p}" for t, p, _ in r["flowers"]),
                        ", ".join(dict.fromkeys(c for _, _, c in r["flowers"] if c)), r["plants"], r["spikes"], r["style"],
                        r["pot"], r["maker"], r["photos"], ", ".join(r["tags"]), r["note"],
                        local_date(r["created"]), "Đã ẩn" if r["hidden"] else "Đang bán"])
        return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="kho-anh-{date.today():%Y-%m-%d}.csv"'})

    # --- send several products at once ("Gửi loạt") -----------------------------

    @app.get("/gui-loat")
    def batch_page(request: Request, ids: str = "", anh: str = "chinh", conn=Depends(get_conn)):
        all_photos = anh == "tat-ca"
        items, skipped = batch.collect(conn, batch.parse_ids(ids), all_photos=all_photos)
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

    SHAPES = {"doc": (667, 1000), "vuong": (800, 800), "ngang": (1000, 667)}     # editor sample: 2:3, 1:1, 3:2

    def sample_photo(conn, shape):
        """A photo to judge the layout on (the newest sendable one, else a plain gradient), cut to the chosen shape."""
        from PIL import Image, ImageOps
        row = conn.execute(
            "SELECT ph.original_path FROM photo ph JOIN product p ON p.id = ph.product_id"
            " JOIN collection c ON c.id = p.collection_id WHERE p.hidden = 0 AND COALESCE(ph.shareable, c.default_shareable) = 1"
            " ORDER BY ph.id DESC LIMIT 1").fetchone()
        base = None
        if row and (photos_root / row[0]).is_file():
            with Image.open(photos_root / row[0]) as im:
                im.load()
                base = images.resize_long_edge(images.normalize(im), 1200)
        if base is None:
            base = Image.linear_gradient("L").resize((600, 800)).convert("RGB")
        return ImageOps.fit(base, SHAPES.get(shape, SHAPES["doc"]), Image.LANCZOS)

    def jpeg(im, quality=85):
        from io import BytesIO
        buf = BytesIO()
        im.save(buf, "JPEG", quality=quality)
        return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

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
            "has_logo": has, "logo_size": size, "logo_version": version, "layout": layout.load(conn),
            "layout_default": layout.clean(None)[0], "errors": errors or [], "saved": saved,
            "per_photo": False, "save_url": "/cau-hinh-anh/luu", "preview_url": "/cau-hinh-anh/xem-truoc?shape=doc",
            "sample_url": "/cau-hinh-anh/mau.jpg?shape=doc", "sample_code": "V3-LL-9001",
            "editor_title": "Bước 2. Bố cục chung của cửa hàng",
            "editor_hint": "Chọn một kiểu có sẵn rồi chỉnh thêm, hoặc kéo logo và mã tới chỗ bạn muốn. Bấm Lưu bố cục thì mọi ảnh đã có tự được vẽ lại theo bố cục mới (ảnh có bố cục riêng giữ nguyên)."}, status_code=status)

    @app.get("/cau-hinh-anh")
    def logo_page(request: Request, saved: str = "", conn=Depends(get_conn)):
        return render_logo(request, conn, saved=saved)

    @app.get("/cau-hinh-anh/logo.png")
    @app.get("/logo.png")                                   # for the editors staff use too (/cau-hinh-anh is admin only)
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
    async def layout_save(request: Request, conn=Depends(get_conn)):
        """The editor sends the whole layout as JSON."""
        try:
            raw = await request.json()
        except ValueError:
            return JSONResponse({"errors": ["Dữ liệu gửi lên không đọc được"]}, status_code=422)
        errors = layout.save(conn, raw)
        if errors:
            return JSONResponse({"errors": errors}, status_code=422)
        return {"ok": True}

    @app.get("/cau-hinh-anh/mau.jpg")
    def layout_sample(shape: str = "doc", conn=Depends(get_conn)):
        """The sample photo alone: the editor lays its draggable blocks over it."""
        return jpeg(sample_photo(conn, shape))

    @app.get("/cau-hinh-anh/xem-truoc")
    def layout_preview(l: str = "", shape: str = "doc", conn=Depends(get_conn)):
        """The sample photo drawn for real with the layout in `l` (JSON; nothing is saved)."""
        import json
        try:
            lay, errors = layout.clean(json.loads(l)) if l else (layout.load(conn), [])
        except ValueError:
            lay, errors = layout.load(conn), []
        if errors:
            raise HTTPException(422, "; ".join(errors))
        rules = conn.execute("SELECT * FROM collection WHERE code = 'lan'").fetchone()
        out = images._compose(sample_photo(conn, shape), "V3-LL-9001", rules,
                              {"layout": lay, "logo": images._load_logo(photos_root), "mode": None, "slot": None, "corner": None})
        return jpeg(out)

    @app.post("/cau-hinh-anh/ap-dung")
    def logo_apply():
        rerender.start(db_path, photos_root)
        return RedirectResponse("/cau-hinh-anh?saved=applying#jobstate", status_code=303)

    @app.get("/cau-hinh-anh/tien-do")
    def logo_progress():
        return rerender.status()

    # --- loose photos: no product, only the logo and an optional free text (/anh-roi) ---------------

    def loose_row(conn, photo_id):
        """The photo, or None for id 0 (the common look of every loose photo)."""
        row = loose.get(conn, photo_id) if photo_id else None
        if photo_id and row is None:
            raise HTTPException(404, "Không tìm thấy ảnh")
        return row

    @app.get("/anh-roi")
    def loose_page(request: Request, saved: str = "", n: int = 0, conn=Depends(get_conn)):
        return templates.TemplateResponse(request, "loose.html", {
            "photos": loose.all_photos(conn), "has_logo": images.logo_file(photos_root).is_file(), "saved": saved, "n": n,
            "errors": request.query_params.getlist("err")})

    @app.post("/anh-roi/tai-len")
    def loose_upload(photo: list[UploadFile] = File([]), conn=Depends(get_conn)):
        with tempfile.TemporaryDirectory() as tmp:
            saved, errors = entry.save_uploads([p for p in photo if p.filename], tmp)
            for path, name in saved:
                loose.add(conn, photos_root, path, name)
        return RedirectResponse("/anh-roi?" + urlencode([("saved", "up"), ("n", len(saved))] + [("err", e) for e in errors]), status_code=303)

    @app.get("/anh-roi/zip")
    def loose_zip(id: list[int] = Query([]), conn=Depends(get_conn)):
        data, count = loose.zip_bytes(conn, photos_root, set(id))
        if not count:
            raise HTTPException(404, "Chưa có ảnh nào")
        return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{loose.zip_name()}"'})

    @app.get("/anh-roi/{photo_id}/anh.jpg")
    def loose_image(photo_id: int, size: str = "full", tai: int = 0, conn=Depends(get_conn)):
        row = loose_row(conn, photo_id) if photo_id else None
        if row is None:
            raise HTTPException(404)
        f = photos_root / row["thumb_path" if size == "thumb" else "stamped_path"]
        if not f.is_file():
            raise HTTPException(404)
        headers = {"Cache-Control": "no-cache"}
        if tai:
            headers["Content-Disposition"] = f'attachment; filename="anh-roi-{photo_id}.jpg"'      # the upload name may not be ASCII
        return FileResponse(f, media_type="image/jpeg", headers=headers)

    @app.get("/anh-roi/{photo_id}/sua")
    def loose_edit(request: Request, photo_id: int, conn=Depends(get_conn)):
        row = loose_row(conn, photo_id)
        lay, text = loose.look(conn, row)
        base = loose.base(conn, photos_root, photo_id)
        has = images.logo_file(photos_root).is_file()
        url = f"/anh-roi/{photo_id}"
        return templates.TemplateResponse(request, "loose_edit.html", {
            "row": row, "own": bool(row and row["layout"]) or (not row and settings.get(conn, "loose_layout") != ""),
            "layout": lay, "layout_default": loose.common(conn)[0] if row else layout.load(conn), "text": text, "has_logo": has,
            "per_photo": True, "text_mode": True, "save_url": f"{url}/luu", "preview_url": f"{url}/xem-truoc",
            "sample_url": f"{url}/nen.jpg", "sample_code": text, "back_url": "/anh-roi",
            "editor_title": "Bố cục riêng cho ảnh này" if row else "Bố cục chung cho mọi ảnh rời",
            "editor_hint": ("Kéo logo và chữ tới chỗ hợp với ảnh này. Chỉ ảnh này đổi." if row else
                            "Kéo logo và chữ trên ảnh mẫu (ảnh rời mới nhất). Bấm Lưu thì mọi ảnh rời đang theo bố cục chung được vẽ lại."),
            "reset_label": "Theo bố cục chung" if row else "Về bố cục logo của cửa hàng",
            "save_label": "Lưu cho ảnh này" if row else "Lưu cho cả loạt",
            "logo_version": images.logo_file(photos_root).stat().st_mtime_ns if has else None,
            "aspect": f"{base.width} / {base.height}" if base else "2 / 3"})

    @app.get("/anh-roi/{photo_id}/nen.jpg")
    def loose_base(photo_id: int, conn=Depends(get_conn)):
        loose_row(conn, photo_id)
        return jpeg(loose.base(conn, photos_root, photo_id) or sample_photo(conn, "doc"))

    @app.get("/anh-roi/{photo_id}/xem-truoc")
    def loose_preview(photo_id: int, l: str = "", t: str = "", conn=Depends(get_conn)):
        """The photo drawn for real with the layout in `l` (JSON) and the text `t` (nothing is saved)."""
        import json
        row = loose_row(conn, photo_id)
        try:
            lay, errors = layout.clean(json.loads(l)) if l else (loose.look(conn, row)[0], [])
        except ValueError:
            lay, errors = loose.look(conn, row)[0], []
        text, terr = loose.clean_text(t)
        if errors or terr:
            raise HTTPException(422, "; ".join(errors + terr))
        base = loose.base(conn, photos_root, photo_id) or sample_photo(conn, "doc")
        return jpeg(loose.draw(conn, photos_root, base, lay, text))

    @app.post("/anh-roi/{photo_id}/luu")
    async def loose_save(request: Request, photo_id: int, conn=Depends(get_conn)):
        """The editor sends {"layout": {...}, "text": "..."}."""
        loose_row(conn, photo_id)
        try:
            raw = await request.json()
            lay, text = raw["layout"], str(raw.get("text", ""))
        except (ValueError, KeyError, TypeError):
            return JSONResponse({"errors": ["Dữ liệu gửi lên không đọc được"]}, status_code=422)
        errors = (loose.set_own(conn, photos_root, photo_id, lay, text) if photo_id
                  else loose.save_common(conn, photos_root, lay, text))
        return JSONResponse({"errors": errors}, status_code=422) if errors else {"ok": True}

    @app.post("/anh-roi/{photo_id}/mac-dinh")
    def loose_reset(photo_id: int, conn=Depends(get_conn)):
        loose_row(conn, photo_id)
        if photo_id:
            loose.set_own(conn, photos_root, photo_id, None, None)
        else:
            loose.reset_common(conn, photos_root)
        return {"ok": True}

    @app.post("/anh-roi/xoa")
    def loose_delete(id: list[int] = Form([]), conn=Depends(get_conn)):
        for i in id:
            loose.delete(conn, photos_root, i)
        return RedirectResponse(f"/anh-roi?saved=del&n={len(id)}", status_code=303)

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
    app = create_app()
    rerender.start_if_stale(os.environ.get("KHO_DB", db.DEFAULT_DB), Path(os.environ.get("KHO_PHOTOS", "photos")))
    uvicorn.run(app, host=host, port=port, access_log=False)
