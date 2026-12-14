> **Cập nhật 2026-12-14:** đã bỏ hẳn **thợ làm** (ô chọn, bộ lọc, danh mục, cột CSV, trường `maker` của API). Trong dòng nhập nhanh, `anh khanh` giờ vào ghi chú. Cột `product.maker` vẫn giữ dữ liệu cũ. Các đoạn nói về thợ dưới đây là lịch sử thiết kế.

> **Cập nhật 2026-11-20:** giá lẻ và giá sỉ đã bỏ, thay bằng giá chậu (chỉ admin nhập) và giá tham khảo theo công thức. Xem `docs/yeu-cau-dang-nhap-va-gia.md`. Các đoạn nói về giá lẻ, giá sỉ và `price_visibility` dưới đây là lịch sử thiết kế.

# Nhập nhanh, thợ làm, màu hoa, bảng nội bộ

> Trạng thái: **đã làm xong phần code (2026-11-18)**, chưa đưa lên server thật, chưa nối Javis (bước 5 và 6 mục 8). Câu hỏi mở ở mục 9 vẫn cần chủ trả lời; code đang dùng mặc định: mỗi mã hoa một màu, "bầu" = cây, tin không ảnh vẫn tạo được, bảng mở cho nhân viên.
>
> Đã chốt với chủ: tin nhắn **luôn ghi kiểu trồng**. "anh khanh" trong tin là **thợ làm**. Cần thêm **màu hoa** và một **trang bảng nội bộ**.

## 1. Mục tiêu

1. **Nhập nhanh.** Nhân viên chỉ gõ một dòng, ví dụ `242 - 4 bầu - tc - anh khanh`, là hệ thống tạo mẫu, cấp mã và chèn mã lên ảnh, giống như khi điền form `/them`. Dòng này nhập được qua hai đường:
   - **B. Qua Zalo:** nhân viên nhắn qua Pancake, Javis chuyển nguyên văn tin và ảnh tới API. **Server tự đọc tin**, Javis không tự đoán.
   - **E. Trên web:** chế độ "Gõ 1 dòng" trong phần Tạo mã của `/them`. Gõ đến đâu form tự điền đến đó, nhân viên xem lại rồi bấm Lưu.
2. **Thợ làm:** mỗi mẫu ghi người cắm.
3. **Màu hoa:** mỗi mã hoa có thêm màu.
4. **Bảng nội bộ** `/bang`: xem toàn bộ kho dạng bảng (không có ảnh), có tìm, lọc, sắp xếp, chọn cột, xuất CSV.

Cả hai đường nhập dùng **chung một bộ đọc** (`app/quick.py`).

Không làm: đọc tin bằng AI ở server, webhook Pancake gọi thẳng server (sẽ phải mở server ra internet), server tự tải ảnh theo link.

## 2. Dữ liệu mới

### 2.1 Thợ làm

- Thêm danh mục mới `maker` vào bảng `category` (cùng chỗ với kiểu trồng và loại chậu): mã ngắn và tên, ví dụ `KH` = "Khánh". Danh sách thợ được sửa ở `/danh-muc`, giống kiểu trồng: thêm, đổi tên, ẩn. Không xóa thợ đã có mẫu.
- Thêm cột `product.maker` (mã thợ, không bắt buộc).
- Dùng danh mục thay vì gõ chữ tự do, để lọc được và không bị lệch kiểu "Khánh", "khanh", "a Khánh".
- Form `/them` và `/p/.../sua` có thêm ô chọn **Thợ làm**. Đổi thợ thì ghi vào nhật ký thay đổi.
- Trang chi tiết mẫu hiện tên thợ. Mô tả gửi khách **không** có tên thợ.

### 2.2 Màu hoa

- Màu gắn với **mã hoa** (V3 luôn là cùng một màu), nên chỉ đặt một lần, không phải gõ lại mỗi lần nhập mẫu.
- Thêm danh mục `flower` trong `category`: `code` là mã hoa, `name` là màu, ví dụ `V3` = "Trắng", `A33` = "Tím". Ở `/danh-muc` có thêm danh sách **Mã hoa**, mỗi dòng có cột **Màu**.
- Mã hoa mới (chưa có trong danh mục) vẫn dùng được ngay. Màu để trống, bảng nội bộ hiện "chưa có màu" để chủ điền sau.
- Màu hiện ở: trang chi tiết mẫu, bảng nội bộ, ô lọc "Màu" (trang tra cứu `/` và `/bang`), tìm kiếm (gõ `trắng` ra các mẫu có hoa trắng).
- Nếu một mã hoa có thể có nhiều màu thì cách này không đủ, xem câu hỏi 1 ở mục 9.

### 2.3 Migration `0010_quick_maker_color.sql`

```sql
-- Who made the arrangement (category kind 'maker'), and one row per Zalo message turned into a product.
ALTER TABLE product ADD COLUMN maker TEXT;
CREATE INDEX product_maker ON product(maker);

CREATE TABLE quick_entry (
  message_id TEXT PRIMARY KEY,            -- Pancake message id: the same message never creates two products
  product_id INTEGER NOT NULL REFERENCES product(id),
  text       TEXT NOT NULL,
  sender     TEXT,
  at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP   -- UTC
);

-- Flower colours: category kind 'flower', code = flower code, name = colour. Fill in from flower codes already used.
INSERT OR IGNORE INTO category (kind, code, name)
SELECT DISTINCT 'flower', flower_code, '' FROM product_flower;
```

## 3. Cú pháp nhập nhanh

Các phần cách nhau bằng dấu `-`, dấu `,`, hoặc xuống dòng. Không phân biệt hoa thường, gõ có dấu hay không dấu đều được (dùng `db.fold`).

| Phần | Cách gõ | Ví dụ | Ra |
|---|---|---|---|
| Hoa | mã hoa + số cây (`bầu`, `cây`, `c`, `x`) | `242 - 4 bầu`, `242 x4`, `242 4c` | 242 × 4 cây, 1 vòi |
| Hoa 2 vòi | thêm `mini`, `2v` hoặc `2 vòi` (trước hoặc sau mã); không ghi là 1 vòi | `242 mini 4 bầu`, `V3 2v x3`, `V3-2v 3 bầu` | V3-2v × 3 |
| Nhiều hoa | nối bằng `+` | `V3 x5 + A33 x10` | 2 dòng hoa |
| **Kiểu trồng** (bắt buộc) | mã hoặc tên trong danh mục | `tc`, `tiểu cảnh`, `leo lũa` | TC |
| **Thợ làm** | tên hoặc mã thợ, có hay không có `anh`/`chị`/`a`/`c` | `anh khanh`, `khánh`, `KH` | KH |
| Loại chậu | mã hoặc tên trong danh mục | `bt`, `bát tràng` | BT |
| Giá lẻ | số + `k` / `tr` / `đ` | `850k`, `1.5tr`, `1tr5`, `1.500.000đ` | 850.000; 1.500.000 |
| Giá sỉ | `sỉ` + giá | `sỉ 1.2tr` | 1.200.000 |
| Ảnh nội bộ | `nội bộ` hoặc `thiệp` | `có thiệp` | ảnh "chỉ nội bộ" |
| Ghi chú | phần còn lại | `khách đặt tết` | ghi chú |

Ví dụ:

```
242 - 4 bầu - tc - anh khanh                    → 242 × 4, Tiểu cảnh, thợ Khánh           → mã 242-TC-12001
V3 x5 + A33 x10 - tt - bt - 1.5tr - chị lan      → V3 ×5, A33 ×10, Truyền thống, Bát Tràng, 1.500.000, thợ Lan
V3 2v x3 - ll - khanh - thiệp sinh nhật          → V3-2v ×3, Leo lũa, thợ Khánh, ảnh nội bộ, ghi chú "thiệp sinh nhật"
```

Quy tắc khi có chỗ mơ hồ, để kết quả luôn đoán trước được:

1. **Thiếu kiểu trồng thì báo lỗi** "Thiếu kiểu trồng (TT/TC/LL)", không dùng kiểu mặc định.
2. Một từ trùng với mã kiểu trồng, mã chậu hoặc mã thợ thì được hiểu theo danh mục đó. Mã hoa luôn phải có số cây đi kèm.
3. Số cây đứng ở phần riêng (`242 - 4 bầu`) thì gắn vào mã hoa đứng ngay trước nó mà chưa có số cây.
4. Số trơn không có đơn vị và không đứng sau mã hoa (ví dụ `- 500 -`) thì **báo lỗi**, không đoán.
5. Một phần bắt đầu bằng `anh`/`chị`/`a`/`c` mà tên không có trong danh mục thợ thì **báo lỗi** "Không có thợ tên khanh. Thêm ở /danh-muc". Một phần khác mà không nhận ra được thì đưa vào ghi chú, kèm cảnh báo.
6. Tin không có thợ vẫn tạo được, nhưng có cảnh báo "Chưa có thợ làm".
7. Mã hoa chưa có trong danh mục vẫn nhận, kèm cảnh báo "Mã hoa mới: 242 (chưa có màu)" để bắt lỗi gõ nhầm.
8. Danh mục được đọc mới mỗi lần, nên thêm kiểu trồng, chậu hay thợ ở `/danh-muc` là cú pháp nhận luôn.

Kết quả của bộ đọc `quick.parse(conn, text)`:

```json
{
  "flowers": [["242", 1, 4]], "colors": {"242": ""}, "style": "TC", "maker": "KH", "pot_type": null,
  "retail": null, "wholesale": null, "internal": false, "note": "",
  "code": "242-TC-12001",
  "warnings": ["Mã hoa mới: 242 (chưa có màu)"],
  "errors": []
}
```

`code` là mã xem trước (`db.preview_arrangement_code`), **chưa giữ chỗ**.

## 4. E: ô "Điền nhanh" trên trang `/them`

- Ở đầu form có một ô chữ và nút **Điền**.
- Bấm Điền thì JS gọi `POST /them/doc-nhanh` (trả JSON, dùng `quick.parse`) rồi điền vào các ô sẵn có: dòng hoa, kiểu trồng, thợ, chậu, giá, ghi chú, ô "nội bộ" của ảnh. Cảnh báo và lỗi hiện ngay dưới ô.
- Nhân viên xem lại, thêm ảnh, rồi bấm **Lưu** như hiện tại. Đường lưu `/them` giữ nguyên, nên xem trước mã, cảnh báo ảnh trùng, góc đặt mã và logo vẫn chạy như cũ.

## 5. B: API ghi cho Javis

### 5.1 Quyền

Thêm quyền `write` ("Thêm mẫu") vào `SCOPES` trong `app/api.py`. Quyền này **mặc định tắt**. Chủ bật nó cho riêng khóa của Javis ở `/cau-hinh-api`. Từ đây API không còn là "chỉ đọc", nên sửa lại chữ trên trang và docstring. Kết quả `product_json` có thêm `maker` (tên thợ) và màu của từng dòng hoa.

### 5.2 Endpoint `POST /api/v1/nhap-nhanh` (multipart/form-data)

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `text` | có | Nguyên văn tin nhắn |
| `message_id` | có | Mã tin nhắn Pancake, dùng để chống tạo trùng |
| `sender` | có | Tên hoặc mã người gửi, ghi vào nhật ký |
| `photos` | không | File ảnh (Javis tải ảnh từ Pancake rồi gửi file lên) |
| `dry_run` | không | `1` = chỉ đọc và xem trước, không tạo gì |

| Mã HTTP | Khi nào | Nội dung |
|---|---|---|
| 200 | `dry_run=1` | Kết quả `quick.parse` (mục 3) |
| 201 | Đã tạo | `{"id", "code", "url", "photos": [...], "warnings": [...]}` |
| 200 | `message_id` này đã được dùng | `{"duplicate": true, "id", "code"}`, không tạo thêm |
| 422 | Đọc không được hoặc ảnh hỏng | `{"errors": [...]}`, câu tiếng Việt để Javis gửi lại nguyên văn |
| 401, 403 | Sai khóa hoặc khóa thiếu quyền `write` | như các endpoint hiện có |

Nếu có lỗi thì không tạo gì cả, giống form `/them`. Khi tạo thành công thì ghi nhật ký: `db.log_change(conn, pid, "quick_created", None, text, ip=f"api:{key_name}:{sender}")`.

### 5.3 Luồng Javis nên dùng (có bước xác nhận)

```
Nhân viên gửi trong nhóm Zalo "Nhập mẫu": ảnh + "242 - 4 bầu - tc - anh khanh"
Javis → POST nhap-nhanh, dry_run=1
Javis trả lời: "Tạo 242-TC-12001: 242 ×4 cây, Tiểu cảnh, thợ Khánh, 2 ảnh. Mã hoa mới: 242. Trả lời ok để tạo."
Nhân viên: "ok"
Javis → POST nhap-nhanh (cùng text, message_id, ảnh), không có dry_run
Javis trả lời: "Đã tạo 242-TC-12001 · http://.../p/57"
```

- Bước xác nhận nằm hoàn toàn ở phía Javis, nên server không cần bảng "mẫu nháp". Mã chỉ được giữ chỗ khi tạo thật. Khi đã dùng quen thì có thể bỏ bước xác nhận cho tin không có cảnh báo.
- Javis chỉ đọc tin trong **một nhóm Zalo riêng cho nhân viên**, để tin của khách không bao giờ tạo ra mẫu.

## 6. Bảng nội bộ `/bang`

Một trang để xem toàn bộ kho dạng bảng, không có ảnh, tải nhanh, dùng tốt nhất trên máy tính (trên điện thoại thì cuộn ngang). Dùng cho nhân viên. Cột giá sỉ chỉ hiện khi chủ đã đăng nhập (theo `price_visibility` hiện có).

### 6.1 Cột

| Cột | Nội dung | Sắp xếp |
|---|---|---|
| Mã | `242-TC-12001`, bấm vào mở `/p/...` | có |
| Hoa | `242 ×4 (Trắng), A33 ×2 (Tím)` | có (theo mã hoa chính) |
| Màu | các màu của mẫu | có |
| Số cây / Số vòi | tổng | có |
| Kiểu trồng | Tiểu cảnh | có |
| Loại chậu | Bát Tràng | có |
| Thợ làm | Khánh | có |
| Giá lẻ / Giá sỉ | 1.500.000 | có |
| Số ảnh | `2` (`0` hiện màu đỏ: mẫu chưa có ảnh) | có |
| Thẻ | Tết, Khai trương | không |
| Ghi chú | cắt ngắn, rê chuột để xem hết | không |
| Ngày tạo / Ngày sửa | 18/11/2026 (giờ Việt Nam, DB lưu UTC) | có |
| Trạng thái | Đang bán / Đã ẩn | có |

### 6.2 Tính năng

- **Tìm:** một ô tìm chung cho mã, mã hoa, màu, tên thợ, ghi chú. Gõ không dấu cũng được. Dùng lại `search.search` (tham số `q`).
- **Lọc:** kiểu trồng, mã hoa, màu, loại chậu, thợ làm, thẻ, khoảng giá, số cây, ngày tạo từ/đến, có ảnh hay chưa có ảnh, đang bán, đã ẩn hoặc tất cả. Lọc nhiều điều kiện cùng lúc.
- **Sắp xếp:** bấm tiêu đề cột, bấm lần nữa để đảo chiều. Server sắp xếp theo danh sách cột cho phép (không ghép chuỗi SQL từ tham số).
- **Chọn cột:** bật hoặc tắt từng cột. Lựa chọn nhớ trên trình duyệt (`localStorage`).
- **Trang:** 200 dòng mỗi trang. Đầu bảng ghi "Tìm thấy 340 mẫu · 1.250 cây".
- **Link chia sẻ được:** mọi lựa chọn tìm, lọc, sắp xếp, trang đều nằm trên URL (`/bang?flower=V3&maker=KH&sort=-created`), gửi link cho nhau là ra đúng bảng đó.
- **Xuất CSV** theo đúng bộ lọc đang chọn: dùng lại `/xuat-csv`, cho nó nhận cùng tham số lọc, và thêm cột thợ, màu, kiểu trồng, chậu, ngày tạo.
- **Gửi loạt:** tick nhiều dòng rồi bấm "Gửi loạt", chuyển sang `/gui-loat` có sẵn.
- Tiêu đề bảng dính ở trên khi cuộn. Dòng đã ẩn hiện mờ.

Không làm: sửa trực tiếp trong bảng (sửa ở `/p/.../sua` hoặc `/gia-hang-loat`).

### 6.3 Sửa ở đâu

- `search.search`: thêm bộ lọc `maker`, `color`, `created_from`/`created_to`, `has_photo`, `hidden` (đang bán, đã ẩn, tất cả). Thêm các khóa sắp xếp vào `SORTS`. Thêm tham số `page_size`. Trang `/` dùng chung nên cũng có thêm ô lọc Thợ và Màu.
- `search.facts`: thêm `maker` và màu hoa.
- Template mới `table.html`, CSS trong `app.css`. JS chỉ để chọn cột và tick dòng.

## 7. Sửa ở đâu trong code (tổng hợp)

| File | Việc |
|---|---|
| `app/migrations/0010_quick_maker_color.sql` | Cột `maker`, bảng `quick_entry`, nạp sẵn mã hoa đã dùng vào danh mục `flower` |
| `app/catalog.py` | Thêm `maker` và `flower` vào `KINDS`. Riêng `flower`: đếm số mẫu đang dùng theo `product_flower`, ô tên ghi là "Màu", mã cho dài tới 12 ký tự |
| `app/db.py` | `create_arrangement` và `update_product` nhận `maker`. Tạo mẫu thì tự thêm mã hoa mới vào danh mục `flower` (màu để trống) |
| `app/quick.py` (mới) | `parse(conn, text)` |
| `app/search.py` | Bộ lọc mới, sắp xếp, `facts` có thợ và màu, tìm theo màu và tên thợ |
| `app/main.py` | Ô thợ trong `/them` và `/sua`; `POST /them/doc-nhanh`; trang `GET /bang`; `/xuat-csv` nhận bộ lọc. Tách phần "tạo mẫu + thêm ảnh" trong `add_submit` thành hàm dùng chung để API gọi lại |
| `app/api.py` | Quyền `write`, endpoint `nhap-nhanh`, thêm `maker` và màu vào `product_json` |
| Template, static | `add.html`/`add.js` (Điền nhanh, ô thợ), `edit.html`, `detail.html`, `list.html` (lọc Thợ, Màu), `table.html` (mới), `base.html` (thêm link "Bảng") |
| Test | `test_quick.py` (mới, mọi ví dụ và quy tắc ở mục 3), `test_table.py` (mới: lọc, sắp xếp, phân trang, giá sỉ bị ẩn khi chưa đăng nhập), bổ sung `test_add`, `test_edit`, `test_api`, `test_db` |
| Tài liệu | `docs/huong-dan-nhan-vien.md`: thêm mục "Nhập nhanh" (bảng cú pháp) và "Bảng nội bộ"; `README.md`: các màn hình mới; `CONTEXT.md`: trạng thái và nhật ký |

Không cần thư viện mới.

## 8. Thứ tự làm

1. **Thợ làm và màu hoa** (migration, danh mục, form, trang chi tiết). Đây là nền cho các bước sau. Chủ điền danh sách thợ và màu cho các mã hoa đang có.
2. **Bảng nội bộ `/bang`**, cùng CSV theo bộ lọc.
3. **Bộ đọc nhập nhanh và test.** Chốt cú pháp bằng các câu thật mà nhân viên hay gõ.
4. **E: ô Điền nhanh.** Nhân viên dùng thử trên web vài ngày, sửa cú pháp theo thực tế.
5. **B: API ghi.** Đưa lên server thật theo các bước trong CONTEXT.md.
6. **Nối Javis**, có bước xác nhận. Sau khoảng 2 tuần xem nhật ký, quyết định có bỏ bước xác nhận hay không.

Bước 1 và 2 dùng được ngay mà không cần Javis.

## 9. Câu hỏi còn mở

1. **Một mã hoa có lúc mang nhiều màu không** (ví dụ 242 lúc trắng, lúc tím)? Không thì giữ cách ở mục 2.2. Có thì màu phải ghi theo từng chậu (cột `color` ở `product_flower`), và tin nhắn phải ghi thêm màu, ví dụ `242 trắng x4`.
2. **Danh sách thợ** (tên và mã ngắn) để nạp sẵn.
3. **"bầu" luôn có nghĩa là cây** phải không? Cây 2 vòi thì nhân viên hay gõ thế nào?
4. **Tin không kèm ảnh** thì có tạo mẫu không (thêm ảnh sau), hay báo lỗi?
5. Ảnh gửi thành **tin riêng** trước hoặc sau dòng chữ: đề xuất Javis gom các ảnh cùng người gửi trong khoảng 2 phút.
6. Javis có đọc được **một nhóm Zalo riêng** cho việc nhập mẫu không?
7. Bảng nội bộ: **mọi nhân viên** được xem, hay chỉ chủ (khóa bằng mật khẩu chủ như `/xuat-csv`)? Hiện `/xuat-csv` đang khóa. Nếu bảng mở cho nhân viên thì nút xuất CSV chỉ hiện khi chủ đăng nhập.
