# Yêu cầu: Đăng nhập, phân quyền và giá tham khảo theo công thức

> Prompt giao việc cho AI. Đọc `CONTEXT.md` (mục 0) trước, giữ quy ước repo: giao diện và tài liệu tiếng Việt, DB tên tiếng Anh, đổi schema bằng file migration mới `NNNN_*.sql` (không sửa file cũ), không thêm thư viện nếu stdlib làm được, mọi thay đổi có test, chỉ commit khi chủ đồng ý.

## Hiện trạng (để biết sửa ở đâu)

- `app/auth.py`: **một** mật khẩu chủ (`setting.admin_hash`, PBKDF2), cookie ký HMAC `kho_admin`. Nhân viên không cần đăng nhập. Chỉ các đường dẫn trong `LOCKED` bị khóa (middleware `owner_pages` trong `app/main.py`).
- `auth.is_admin(conn, request)` được gọi rải rác trong `main.py` (ẩn mẫu, xóa ảnh, sửa giá sỉ ở `/bang/sua`...).
- Giá: `product.retail_price`, `product.wholesale_price`, `collection.price_visibility`. Dùng ở `search.py`, `batch.py`, `api.py`, `quick.py`, `/bang` (`TABLE_COLS`), `/gia-hang-loat`, CSV, các template `add/edit/detail/table/bulk_price`, `static/add.js`, `static/table.js`.
- Kiểu trồng là `category(kind='style')`: TT, TC, LL. Loại chậu là `category(kind='pot_type')`.

---

## Phần 1. Đăng nhập và phân quyền

### 1.1 Đăng nhập bắt buộc
- Một trang đăng nhập chung `/dang-nhap` (tên đăng nhập + mật khẩu). **Chưa đăng nhập thì không dùng được trang nào**: mọi request HTML chuyển về `/dang-nhap?next=...`, request khác trả 401/403.
- Ngoại lệ không cần đăng nhập: `/dang-nhap`, `/static/*`, `/healthz`, `/api/v1/*` (API vẫn dùng khóa API như cũ, không đổi).
- Giữ middleware chặn Tailscale chỉ dùng API.
- Cookie phiên ký HMAC như hiện tại nhưng chứa **user id** (và hạn 30 ngày). Phiên hết hiệu lực khi tài khoản bị khóa, bị đổi mật khẩu hoặc bị xóa (ví dụ ký kèm một `session_version` của user).
- Nút **Đăng xuất** và tên người đang đăng nhập hiện trên thanh đầu trang (`base.html`).
- Chống dò mật khẩu đơn giản: sai 5 lần liên tiếp thì khóa tên đăng nhập đó 5 phút (đếm trong DB hoặc bộ nhớ, ghi chú `ponytail:` giới hạn nếu dùng bộ nhớ).

### 1.2 Tài khoản
- Bảng mới `app_user`: `id`, `username` (duy nhất, không phân biệt hoa thường), `display_name`, `password_hash` (PBKDF2 như `auth._hash`, salt riêng), `role` (`staff` | `admin`), `active`, `must_change_password`, `session_version`, `created_at`.
- **Tài khoản có sẵn** (migration seed, hash tạo lúc migrate/khởi động nếu bảng trống):

  | Tên đăng nhập | Mật khẩu    | Vai trò  |
  |---------------|-------------|----------|
  | `user`        | `user@123`    | nhân viên |
  | `admin`       | `admin@123456` | admin   |

  Không bắt đổi mật khẩu lần đầu (chủ đã chọn mật khẩu này). Ghi rõ trong README là nên đổi trước khi mở ra ngoài LAN.
- Bỏ cơ chế mật khẩu chủ cũ (`admin_hash`, `scripts\dat_mat_khau.bat`, `python -m app.auth`). Thay script bằng `python -m app.auth reset <username>` để đặt lại mật khẩu khi quên mật khẩu admin.
- Trang **`/tai-khoan`** (chỉ admin): danh sách tài khoản; thêm tài khoản (tên, tên hiển thị, mật khẩu, vai trò); đổi vai trò; khóa/mở khóa; đặt lại mật khẩu. Không cho tự khóa/hạ quyền admin cuối cùng.
- Trang **`/doi-mat-khau`** (mọi người): đổi mật khẩu của chính mình, cần nhập mật khẩu cũ, tối thiểu 6 ký tự.

### 1.3 Phân quyền

| Chức năng | Nhân viên (`staff`) | Admin |
|---|---|---|
| Tra cứu, lọc, xem chi tiết, Gửi loạt, tải ZIP, hướng dẫn | ✅ | ✅ |
| Thêm mẫu (`/them`), nhập nhanh | ✅ | ✅ |
| Sửa mẫu: ghi chú, thợ làm, loại chậu, thẻ, thêm ảnh | ✅ | ✅ |
| **Xem** cột Giá tham khảo và Giá chậu | ✅ (chỉ xem) | ✅ |
| Sửa giá chậu (form sửa, `/bang/sua`, giá hàng loạt) | ❌ | ✅ |
| Sửa giá kiểu trồng, sửa công thức giá | ❌ | ✅ |
| Ẩn mẫu, xóa ảnh, thùng rác | ❌ | ✅ |
| Danh mục, cấu hình ảnh, cấu hình API, hệ thống, xuất CSV | ❌ | ✅ |
| Quản lý tài khoản `/tai-khoan` | ❌ | ✅ |

- Thay mọi `auth.is_admin(...)` bằng một hàm lấy user hiện tại (`auth.current_user(conn, request)` trả dict hoặc `None`) và kiểm tra `role == 'admin'`. Danh sách trang chỉ admin giữ ở **một chỗ** (như `LOCKED` hiện nay, thêm `/tai-khoan`, `/cong-thuc-gia`).
- Nhân viên vào trang chỉ admin: GET hiện trang lỗi 403 tiếng Việt "Trang này chỉ dành cho admin", POST trả 403. Nút/ô admin không hiện với nhân viên (ẩn trên giao diện **và** chặn ở server).
- **Nhật ký thay đổi** (`change_log`, migration 0008) ghi thêm người sửa (`user_id` hoặc `username`), hiển thị tên người ở trang chi tiết.

---

## Phần 2. Giá tham khảo theo công thức

### 2.1 Dữ liệu
- **Xóa hẳn** `product.retail_price`, `product.wholesale_price` và `collection.price_visibility` (migration mới, SQLite: tạo bảng mới rồi chép dữ liệu, giữ nguyên id, mã, khóa ngoại, index). Sao lưu (`scripts\backup.bat`) trước khi chạy trên máy thật.
- Thêm `product.pot_price INTEGER` (giá chậu, nhập tay từng mẫu, có thể trống).
- Thêm giá cho kiểu trồng: `category.price INTEGER` (chỉ dùng cho `kind='style'`), admin sửa ở `/danh-muc`. Đây là giá **một đơn vị** (một cành hoặc một cây, tùy công thức dùng biến nào).
- Công thức lưu trong `setting` (khóa `price_formula`), mặc định: `gia_chau + gia_kieu * so_canh`.

### 2.2 Công thức
- Trang **`/cong-thuc-gia`** (chỉ admin): một ô gõ biểu thức tự do.
- Biến có sẵn (hiện danh sách ngay dưới ô nhập):
  - `gia_chau`: giá chậu của mẫu
  - `gia_kieu`: giá kiểu trồng của mẫu
  - `so_canh`: tổng số cành (vòi) = SUM(số cây × số vòi)
  - `so_cay`: tổng số cây
- Chỉ cho phép số, `+ - * /`, ngoặc `( )` và các biến trên. Đánh giá bằng `ast` của stdlib với danh sách node cho phép; **không dùng `eval`**. Công thức sai (cú pháp, biến lạ, chia 0) thì không cho lưu, báo lỗi tiếng Việt.
- Trước khi lưu: **xem trước** kết quả trên vài mẫu thật (mã, các biến, kết quả).
- Không làm tròn: hiện đúng số tính ra (nếu ra số lẻ do phép chia thì lấy phần nguyên, định dạng `1.234.567 đ`).
- Thiếu bất kỳ biến nào mà công thức dùng (mẫu chưa có giá chậu, kiểu trồng chưa có giá) thì giá tham khảo hiện **"—"**, không coi là 0.
- Giá tham khảo **tính lúc hiển thị**, không lưu vào DB (đổi công thức hay giá kiểu là mọi mẫu đổi theo). Một hàm duy nhất (ví dụ `pricing.reference_price(conn, product)`) dùng cho mọi nơi.

### 2.3 Hiển thị
- Bảng `/bang`: bỏ cột Giá lẻ, Giá sỉ; thêm **"Giá tham khảo (theo cành)"** và **"Giá chậu"**. **Không có cột tổng giá bán.** Cột Giá chậu sửa tại chỗ được với admin; Giá tham khảo chỉ đọc. Sắp xếp được theo cột Giá chậu; Giá tham khảo tính lúc hiển thị nên chưa sắp xếp được (làm sau nếu cần).
- Trang chi tiết, trang tra cứu: hiện Giá tham khảo và Giá chậu (cả nhân viên và admin).
- Form thêm/sửa mẫu: ô **Giá chậu** chỉ hiện với admin; nhân viên không thấy ô giá.
- Lọc theo giá trong tra cứu (`pmin`/`pmax`) chuyển sang lọc theo **giá chậu** (vì giá tham khảo tính động). Ghi chú nếu cần lọc theo giá tham khảo thì làm sau.
- `/gia-hang-loat`: chuyển thành đổi **giá chậu** hàng loạt (chỉ admin).
- Nhập nhanh (`quick.py`): bỏ nhận diện giá lẻ/sỉ. Nếu người nhập là admin thì nhận `chau 500k` thành giá chậu; nhân viên nhập giá thì bỏ qua và báo "Nhân viên không nhập giá".

### 2.4 Giá chỉ dùng nội bộ
- **Không** đưa giá tham khảo hay giá chậu ra ngoài:
  - mô tả chép gửi khách, Gửi loạt (`batch.py`, `search.caption_values`): bỏ dòng giá;
  - API `/api/v1` (`api.py`): bỏ `retail_price`, `wholesale_price` và quyền khóa "Thấy giá sỉ"; không thêm trường giá mới;
  - xuất CSV: bỏ cột giá.
- Cập nhật `/cau-hinh-api` và `docs/` cho khớp (API không còn trả giá).

---

## Phần 3. Test và tài liệu

- Test (unittest, như `tests/`):
  - chưa đăng nhập: mọi trang chuyển về `/dang-nhap`; `/healthz`, `/static`, `/api/v1` (có khóa) vẫn chạy;
  - `user`/`user@123` và `admin`/`admin@123456` đăng nhập được; sai mật khẩu 401; khóa tài khoản thì phiên cũ mất hiệu lực;
  - nhân viên bị 403 ở mọi trang/POST chỉ admin, kể cả sửa giá chậu ở `/bang/sua` và form sửa;
  - công thức: tính đúng ví dụ (giá chậu 500.000, giá kiểu TT 150.000, 3 cây V3 2 vòi: `so_canh` = 6 → 1.400.000; dùng `so_cay` → 950.000); thiếu biến ra "—"; biểu thức nguy hiểm (`__import__`, gọi hàm, thuộc tính) bị từ chối;
  - migration xóa cột giá giữ nguyên số mẫu, mã, ảnh;
  - mô tả gửi khách, API, CSV không chứa giá.
- Sửa test cũ đang dùng `retail`/`wholesale`.
- Cập nhật `README.md`, `docs/huong-dan-nhan-vien.md`, `docs/nhap-nhanh.md`, `CONTEXT.md` (mục 0 và nhật ký quyết định): tài khoản mặc định, cách đổi mật khẩu, cách sửa công thức.

## Đã chốt với chủ (2026-11-20)

- Đăng nhập bắt buộc cho mọi trang; một trang đăng nhập chung.
- Tài khoản mặc định `user` / `user@123` (nhân viên), `admin` / `admin@123456` (admin), không bắt đổi lần đầu.
- Admin tạo được nhiều tài khoản riêng.
- Nhân viên: tra cứu, gửi ảnh, thêm mẫu, nhập nhanh, sửa mẫu trừ giá, xem giá tham khảo.
- Công thức gõ tự do, có biến `so_canh` và `so_cay`, admin tự chọn.
- Giá kiểu trồng: một giá cho mỗi kiểu. Giá chậu: nhập tay từng mẫu.
- Xóa hẳn giá lẻ/sỉ. Không làm tròn. Thiếu dữ liệu hiện "—". Giá không ra ngoài (mô tả khách, API, CSV).

## Trạng thái

Đã làm xong (2026-11-20), migration `0011_users_pricing.sql`, 201 test qua. Cột giá lẻ/sỉ cũ bị xóa: **chạy `scripts\backup.bat` trước khi nâng cấp máy thật**.

## Giả định (chủ sửa nếu sai)

- "Giá tham khảo (theo cành)" là tên cột; con số là kết quả công thức cho cả mẫu, không chia lại cho số cành.
- Nhập nhanh của nhân viên bỏ qua giá; của admin nhận giá chậu.
- Lọc giá trong tra cứu chuyển sang lọc theo giá chậu.
