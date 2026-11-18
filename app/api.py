"""JSON API for outside programs (the owner's AI assistant), protected by API keys.

Mostly read-only; the `write` permission (off by default) also lets a key add a product by quick entry.
Keys and their permissions are managed on the "/cau-hinh-api" page, so access changes need no code change.
A key is sent as  Authorization: Bearer <key>,  X-API-Key: <key>,  or  ?key=<key>.
Only a sha256 of each key is stored; the key itself is shown once when it is created.
"""
import hashlib
import json
import secrets
import sqlite3
import tempfile
from urllib.parse import urlencode

from fastapi import Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response

from app import batch, db, entry, images, quick, search

# (name, label, description, on by default for a new key)
SCOPES = [
    ("products", "Xem mẫu", "Tìm và đọc mẫu: mã, tên, hoa, kiểu trồng, loại chậu, ghi chú", True),
    ("prices", "Giá lẻ", "Thấy giá lẻ. Tắt thì giá hiện là Liên hệ", True),
    ("wholesale", "Giá sỉ", "Thấy giá sỉ", True),
    ("hidden", "Mẫu đã ẩn", "Thấy cả mẫu đã ẩn (mẫu cũ, ngừng bán)", True),
    ("photos", "Ảnh có mã", "Tải ảnh đã chèn mã và thumbnail", True),
    ("internal_photos", "Ảnh chỉ nội bộ", "Thấy cả ảnh có thiệp, tên khách. Không nên bật cho chương trình gửi ảnh cho khách", False),
    ("catalog", "Danh mục", "Đọc danh sách kiểu trồng, loại chậu, mã hoa", True),
    ("batch", "Gửi loạt", "Lấy ảnh và mô tả của nhiều mẫu một lần, kể cả file ZIP", True),
    ("write", "Thêm mẫu", "Tạo mẫu mới từ một dòng nhập nhanh kèm ảnh (POST nhap-nhanh). Chỉ bật cho khóa của chương trình nhận tin nhân viên", False),
    ("url_key", "Gắn khóa vào link ảnh", "Link ảnh trả về có sẵn ?key=, dùng ngay không cần header. Tiện nhưng ai có link là xem được ảnh", False),
]
SCOPE_NAMES = [s[0] for s in SCOPES]

# Shown on the settings page as documentation: (path, needed scope, what it does, example query)
ENDPOINTS = [
    ("/api/v1/ping", "", "Kiểm tra khóa, trả về tên khóa và các quyền", ""),
    ("/api/v1/products", "products", "Tìm mẫu. Tham số: q, style, flower, pot, pmin, pmax, page (48 mẫu mỗi trang)", "?q=V3"),
    ("/api/v1/products/{mã hoặc id}", "products", "Một mẫu theo mã (V3-9-LL-01) hoặc id", ""),
    ("/api/v1/photos/{mã ảnh}", "photos", "File ảnh có mã (JPG). Thêm ?size=thumb để lấy ảnh nhỏ", ""),
    ("/api/v1/catalog", "catalog", "Danh sách kiểu trồng, loại chậu, mã hoa", ""),
    ("/api/v1/batch", "batch", "Nhiều mẫu một lần: codes=mã1,mã2 ; photos=main (ảnh chính) hoặc all", "?codes=V3-9-LL-01&photos=main"),
    ("/api/v1/nhap-nhanh", "write", "POST (multipart): text, message_id, sender, photos, dry_run=1 chỉ đọc và xem trước. 201 = đã tạo, 200 = đọc xong hoặc tin này đã tạo rồi, 422 = lỗi (errors)", ""),
    ("/api/v1/batch.zip", "batch", "Như trên nhưng trả về file ZIP (ảnh và mo-ta.txt)", "?codes=V3-9-LL-01"),
]


# --- keys ---------------------------------------------------------------------

def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _clean(name, scopes):
    name = (name or "").strip()
    if not name or len(name) > 60:
        raise ValueError("Tên khóa phải có từ 1 đến 60 ký tự")
    return name, [s for s in SCOPE_NAMES if s in set(scopes)]


def create_key(conn, name, scopes, note=""):
    """Returns (id, token). The token is not stored: show it now or never."""
    name, scopes = _clean(name, scopes)
    token = "kho_" + secrets.token_urlsafe(24)
    kid = conn.execute("INSERT INTO api_key (name, token_hash, token_hint, scopes, note) VALUES (?,?,?,?,?)",
                       (name, _hash(token), token[-4:], json.dumps(scopes), note or None)).lastrowid
    return kid, token


def update_key(conn, key_id, name, scopes, active):
    name, scopes = _clean(name, scopes)
    if conn.execute("UPDATE api_key SET name = ?, scopes = ?, active = ? WHERE id = ?",
                    (name, json.dumps(scopes), int(bool(active)), key_id)).rowcount == 0:
        raise ValueError("Không tìm thấy khóa")


def regenerate(conn, key_id):
    """New token for the same key (the old token stops working at once). Returns the new token."""
    token = "kho_" + secrets.token_urlsafe(24)
    if conn.execute("UPDATE api_key SET token_hash = ?, token_hint = ? WHERE id = ?",
                    (_hash(token), token[-4:], key_id)).rowcount == 0:
        raise ValueError("Không tìm thấy khóa")
    return token


def delete_key(conn, key_id):
    conn.execute("DELETE FROM api_key WHERE id = ?", (key_id,))


def list_keys(conn):
    return [{**dict(r), "scopes": json.loads(r["scopes"])} for r in conn.execute(
        "SELECT *, datetime(created_at, 'localtime') AS created_local, datetime(last_used_at, 'localtime') AS used_local"
        " FROM api_key ORDER BY id")]


def authenticate(conn, token):
    """The active key for this token (dict with scopes), or None. Counts the use."""
    if not token:
        return None
    r = conn.execute("SELECT * FROM api_key WHERE token_hash = ? AND active = 1", (_hash(token),)).fetchone()
    if r is None:
        return None
    conn.execute("UPDATE api_key SET use_count = use_count + 1, last_used_at = CURRENT_TIMESTAMP WHERE id = ?", (r["id"],))
    return {**dict(r), "scopes": set(json.loads(r["scopes"]))}


def token_from(request):
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return request.headers.get("x-api-key") or request.query_params.get("key") or ""


# --- JSON ---------------------------------------------------------------------

def _iso(sqlite_utc):
    """'2026-11-13 10:52:31' (UTC, as SQLite stores it) -> '2026-11-13T10:52:31Z'."""
    return sqlite_utc.replace(" ", "T") + "Z" if sqlite_utc else None


def product_json(f, scopes, base, token):
    r = f["row"]
    q = {"key": token} if "url_key" in scopes else {}

    def link(code, **extra):
        params = {**extra, **q}
        return f"{base}/api/v1/photos/{code}" + (f"?{urlencode(params)}" if params else "")

    out = {"id": r["id"], "code": r["code"], "name": f["name"],
           "style": {"code": r["style"], "name": r["style_name"]},
           "pot_type": {"code": r["pot_type"], "name": r["pot_name"]} if r["pot_type"] else None,
           "maker": {"code": r["maker"], "name": r["maker_name"]} if r["maker"] else None,
           "flowers": [{"code": c, "spikes": s, "plants": p, "label": search.flower_token(c, s), "color": f["colors"].get(c, "")}
                       for c, s, p in f["flowers"]],
           "plants": f["plants"], "spikes": f["spikes"], "note": r["note"],
           "created_at": _iso(r["created_at"]), "updated_at": _iso(r["updated_at"]), "page_url": f"{base}/p/{r['id']}"}
    if "prices" in scopes:
        out["retail_price"] = r["retail_price"]
    if "wholesale" in scopes:
        out["wholesale_price"] = r["wholesale_price"]
    if "hidden" in scopes:
        out["hidden"] = bool(r["hidden"])
    if "photos" in scopes:
        photos = [p for p in f["photos"] if "internal_photos" in scopes or not p["internal"]]
        out["photos"] = [{"code": p["code"], "main": i == 0, "url": link(p["code"]), "thumb_url": link(p["code"], size="thumb"),
                          "width": p["width"], "height": p["height"], **({"internal": p["internal"]} if "internal_photos" in scopes else {})}
                         for i, p in enumerate(photos)]
    return out


# --- routes ---------------------------------------------------------------------

def register(app, get_conn, photos_root):
    def current_key(request: Request, conn=Depends(get_conn)):
        key = authenticate(conn, token_from(request))
        if key is None:
            raise HTTPException(401, "Thiếu hoặc sai khóa API (gửi Authorization: Bearer <khóa>)")
        return key

    def need(key, *scopes):
        missing = [s for s in scopes if s not in key["scopes"]]
        if missing:
            raise HTTPException(403, f"Khóa này chưa được cấp quyền: {', '.join(missing)}")

    def base(request):
        return str(request.base_url).rstrip("/")

    @app.get("/api/v1/ping")
    def ping(key=Depends(current_key)):
        return {"ok": True, "key": key["name"], "scopes": sorted(key["scopes"])}

    @app.get("/api/v1/products")
    def products(request: Request, q: str = "", style: str = "", flower: str = "", pot: str = "",
                 pmin: int | None = None, pmax: int | None = None, tag: str = "", plants: int | None = None,
                 spikes: int | None = None, page: int = Query(1, ge=1),
                 key=Depends(current_key), conn=Depends(get_conn)):
        need(key, "products")
        price_filters = {"price_min": pmin, "price_max": pmax} if "prices" in key["scopes"] else {}
        items, total = search.search(conn, q=q, style=style, flower=flower, pot_type=pot, page=page, tag=tag, plants=plants, spikes=spikes,
                                     show_hidden="hidden" in key["scopes"], **price_filters)
        facts = search.facts(conn, [it["id"] for it in items])
        return {"total": total, "page": page, "page_size": search.PAGE_SIZE,
                "items": [product_json(facts[it["id"]], key["scopes"], base(request), token_from(request)) for it in items]}

    @app.get("/api/v1/products/{ref}")
    def product(request: Request, ref: str, key=Depends(current_key), conn=Depends(get_conn)):
        need(key, "products")
        ids, _ = batch.ids_for_codes(conn, ref)
        f = search.facts(conn, ids).get(ids[0]) if ids else None
        if f is None or (f["row"]["hidden"] and "hidden" not in key["scopes"]):
            raise HTTPException(404, "Không tìm thấy mẫu")
        return product_json(f, key["scopes"], base(request), token_from(request))

    @app.get("/api/v1/photos/{photo_code}")
    def photo(photo_code: str, size: str = "full", key=Depends(current_key), conn=Depends(get_conn)):
        need(key, "photos")
        r = conn.execute(
            "SELECT ph.stamped_path, ph.thumb_path, p.hidden, (COALESCE(ph.shareable, c.default_shareable) = 0) AS internal"
            " FROM photo ph JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
            " WHERE ph.photo_code = ?", (photo_code,)).fetchone()
        if (r is None or (r["internal"] and "internal_photos" not in key["scopes"])
                or (r["hidden"] and "hidden" not in key["scopes"])):
            raise HTTPException(404, "Không tìm thấy ảnh")
        path = photos_root / (r["thumb_path"] if size == "thumb" else r["stamped_path"])
        if not path.is_file():
            raise HTTPException(404, "Không tìm thấy ảnh")
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/api/v1/catalog")
    def catalog_(key=Depends(current_key), conn=Depends(get_conn)):
        need(key, "catalog")
        opts = search.filter_options(conn)
        return {"styles": [{"code": c, "name": n} for c, n in opts["styles"]],
                "pot_types": [{"code": c, "name": n} for c, n in opts["pot_types"]],
                "flowers": opts["flowers"],
                "tags": [{"code": c, "name": n} for c, n in opts["tags"]]}

    def batch_items(conn, key, codes, photos):
        ids, unknown = batch.ids_for_codes(conn, codes)
        items, skipped = batch.collect(conn, ids, all_photos=photos == "all",
                                       include_internal="internal_photos" in key["scopes"],
                                       include_hidden="hidden" in key["scopes"],
                                       show_price="prices" in key["scopes"], show_wholesale="wholesale" in key["scopes"])
        skipped_codes = [r[0] for r in conn.execute(
            f"SELECT code FROM product WHERE id IN ({','.join('?' * len(skipped))})", skipped)] if skipped else []
        return items, unknown + skipped_codes

    @app.get("/api/v1/batch")
    def batch_json(request: Request, codes: str = "", photos: str = "main", key=Depends(current_key), conn=Depends(get_conn)):
        need(key, "batch", "products")
        items, not_found = batch_items(conn, key, codes, photos)
        facts = search.facts(conn, [it["id"] for it in items])
        out = []
        for it in items:
            p = product_json(facts[it["id"]], key["scopes"], base(request), token_from(request))
            p["caption"] = it["caption"]
            if "photos" in p:
                chosen = {ph["code"] for ph in it["photos"]}
                p["photos"] = [ph for ph in p["photos"] if ph["code"] in chosen]
            out.append(p)
        return {"items": out, "text": batch.combined_text(items), "not_found": not_found}

    @app.post("/api/v1/nhap-nhanh")
    def quick_entry(request: Request, text: str = Form(""), message_id: str = Form(""), sender: str = Form(""),
                    dry_run: str = Form(""), photos: list[UploadFile] = File([]),
                    key=Depends(current_key), conn=Depends(get_conn)):
        """One staff message (text + photos) -> a new product. Nothing is created when anything is wrong."""
        need(key, "write")
        parsed = quick.parse(conn, text)
        if dry_run.strip() in ("1", "true"):
            return parsed
        message_id, sender = message_id.strip(), sender.strip()
        errors = list(parsed["errors"]) + (["Thiếu message_id"] if not message_id else []) + (["Thiếu sender"] if not sender else [])
        dup = conn.execute("SELECT q.product_id, p.code FROM quick_entry q JOIN product p ON p.id = q.product_id"
                           " WHERE q.message_id = ?", (message_id,)).fetchone() if message_id else None
        if dup:
            return {"duplicate": True, "id": dup["product_id"], "code": dup["code"]}
        with tempfile.TemporaryDirectory() as tmp:
            saved, upload_errors = entry.save_uploads([f for f in photos if f.filename], tmp)
            errors += upload_errors
            if errors:
                return JSONResponse({"errors": errors}, status_code=422)
            try:
                pid, code = db.create_arrangement(conn, [tuple(x) for x in parsed["flowers"]], parsed["style"],
                                                  pot_type=parsed["pot_type"], retail_price=parsed["retail"],
                                                  wholesale_price=parsed["wholesale"], note=parsed["note"] or None,
                                                  maker=parsed["maker"])
                conn.execute("INSERT INTO quick_entry (message_id, product_id, text, sender) VALUES (?,?,?,?)",
                             (message_id, pid, text, sender))
            except (ValueError, sqlite3.IntegrityError) as e:
                return JSONResponse({"errors": [str(e)]}, status_code=422)
            db.log_change(conn, pid, "quick_created", None, text, ip=f"api:{key['name']}:{sender}")
            warnings, done = list(parsed["warnings"]), []
            for path, name in saved:                       # a photo that fails must not undo the product (it is already numbered)
                try:
                    flag = 0 if parsed["internal"] else None
                    done.append(images.add_photo(conn, pid, path, photos_root, shareable=flag, postable=flag, old_filename=name))
                except Exception as e:
                    warnings.append(f"Ảnh «{name}» chưa xử lý được: {e}")
        return JSONResponse({"id": pid, "code": code, "url": f"{base(request)}/p/{pid}", "photos": done, "warnings": warnings},
                            status_code=201)

    @app.get("/api/v1/batch.zip")
    def batch_zip(codes: str = "", photos: str = "main", key=Depends(current_key), conn=Depends(get_conn)):
        need(key, "batch", "photos")
        items, _ = batch_items(conn, key, codes, photos)
        if not items:
            raise HTTPException(404, "Không có mẫu nào trong danh sách codes")
        return Response(batch.zip_bytes(items, photos_root), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{batch.zip_name()}"'})
