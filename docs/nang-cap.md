# Kho ảnh chậu lan: đánh giá và danh sách nâng cấp

Ngày đánh giá: 2026-11-16. Phạm vi: toàn bộ `app/` (backend, template, JS, CSS), `scripts/`, tài liệu. 144 test đều qua.
Các mục dưới đây rút ra từ đọc code; mục nào ghi "chưa chạy thử" là suy ra từ code, chưa tái hiện.

Công: **S** dưới 1 giờ · **M** khoảng nửa ngày · **L** từ 1 ngày trở lên.

## 1. Nhận xét chung

Nền tảng tốt: mã bất biến có bộ đếm trong transaction, ảnh gốc không bao giờ bị sửa, xóa là chuyển vào thùng rác, sao lưu có kiểm tra toàn vẹn, kiểm tra đầu vào kỹ, API có quyền theo khóa. Code gọn, ít phụ thuộc.

Chỗ yếu tập trung ở ba nhóm:
- **An toàn dữ liệu ngoài máy:** ảnh và code chỉ có trên một ổ đĩa.
- **Không có đăng nhập** trong khi cổng 8000 đã mở cho Tailscale.
- **Độ hoàn thiện giao diện:** phản hồi sau thao tác, trang lỗi, phân trang, biểu tượng app.

## 2. Cần sửa (lỗi và rủi ro)

| # | Vấn đề | Ở đâu | Cách sửa | Công |
|---|---|---|---|---|
| 1 | **Thiết bị Tailscale vào được toàn bộ web**, không chỉ API. Máy Javis mở được `/cau-hinh-api` và tự tạo khóa đủ quyền, sửa và xóa mẫu. Quyền theo khóa mất tác dụng. | `scripts/allow_tailscale.ps1` mở cổng 8000; `app/main.py` không phân biệt nguồn | Middleware: máy khách thuộc `100.64.0.0/10` chỉ được gọi `/api/v1/*` và `/healthz` | S |
| 2 | **Ảnh cũ còn hiện tới 1 giờ sau khi đổi.** Đổi ảnh chính (hai ảnh hoán đổi mã), đổi góc mã, "Áp dụng lại cho mọi ảnh": trình duyệt vẫn dùng bản đã lưu, nhân viên có thể gửi khách ảnh cũ. | `app/main.py:117` (`max-age=3600`) | Đổi thành `no-cache` (trình duyệt hỏi lại bằng ETag, trả 304 nếu không đổi) | S |
| 3 | **Số ảnh bị dùng lại**, trái quy ước. Xóa ảnh số lớn nhất rồi thêm ảnh mới thì ảnh mới nhận lại số đó; xóa tiếp thì file trong thùng rác bị ghi đè (chưa chạy thử). | `app/images.py:372` (`MAX(photo_no)+1`), `:295` | Lưu số ảnh lớn nhất đã cấp trên `product`, hoặc thêm giờ vào tên thư mục thùng rác | S |
| 4 | **Lỗi hiện ra là JSON hoặc chữ trơn.** Mở mẫu đã ẩn hay địa chỉ sai, nhân viên thấy `{"detail": "..."}`; lỗi 500 thấy "Internal Server Error". | `app/main.py` (chỉ có handler cho `OverflowError`) | Một template `error.html` và handler cho `HTTPException` và `Exception`, có nút về Tra cứu | S |
| 5 | **Sửa mẫu không nguyên khối.** Các bước (giá, cờ, vẽ lại, xóa, đổi ảnh chính, thêm ảnh) chạy lần lượt; file gốc thiếu thì dừng giữa chừng với lỗi 500, một phần đã lưu. | `app/main.py:229-272` | Kiểm tra file gốc trước khi làm; bắt lỗi từng ảnh và báo trên trang sửa | M |
| 6 | **Hai người sửa cùng một mẫu:** người lưu sau đè người lưu trước mà không báo. | `db.update_product` | Gửi kèm `updated_at` trong form, khác thì báo "mẫu vừa được người khác sửa" | S |
| 7 | README dòng 66 ghi `scriptsackup.bat` (mất `\b`). | `README.md:66` | Sửa thành `scripts\backup.bat` | S |
| 8 | ZIP gửi loạt dựng hoàn toàn trong RAM (tối đa 100 mẫu, mọi ảnh). | `app/batch.py:58` | Chưa cần sửa; khi kho lớn thì ghi ra file tạm rồi trả `FileResponse` | - |

## 3. Nâng cấp giao diện

| # | Việc | Ở đâu | Công |
|---|---|---|---|
| 9 | **Phản hồi khi chép.** Thông báo luôn là "Đã chép mô tả" (kể cả khi chép địa chỉ) và nằm ở đầu trang, bấm ở mẫu thứ 10 của Gửi loạt thì không thấy gì. Đổi chữ ngay trên nút thành "Đã chép ✓" trong 2 giây. | `app/static/app.js:83-88` | S |
| 10 | **Phân trang.** "Xem thêm" chuyển sang trang 2 và bỏ trang 1, không có đường quay lại. Nối thêm kết quả vào lưới (fetch rồi append), hoặc thêm "Trang trước". | `templates/list.html:54`, `app.js` | S |
| 11 | **Biểu tượng và "Thêm vào màn hình chính".** Chưa có favicon (mỗi trang một lỗi 404) và chưa có `manifest.json`, nên biểu tượng trên điện thoại là ảnh chụp trang. Thêm icon 192/512 và manifest. | `app/static/`, `base.html` | S |
| 12 | **Trang chi tiết tải mọi ảnh 1600 px ngay.** Thêm `loading="lazy"` từ ảnh thứ hai và `width`/`height` (đã có trong DB) để trang không giật. | `templates/detail.html:20` | S |
| 13 | **Chặn lưu khi mã xem trước đang báo lỗi**, vì lỗi từ máy chủ làm mất ảnh đã chọn. Thêm chữ "Đang lưu…" trên nút khi tải ảnh lên. | `app/static/add.js`, `app.js:64` | S |
| 14 | **Sắp xếp kết quả:** mới nhất (hiện tại), giá tăng, giá giảm. | `search.search`, `list.html` | S |
| 15 | **Tìm rộng hơn:** ô tìm khớp cả ghi chú và tên loại chậu ("chậu sóng", "bát tràng"). | `app/search.py:57` | S |
| 16 | **Lọc theo số cây và số vòi** (có trong thiết kế mục C, chưa làm). View `product_totals` đã có sẵn. | `search.search`, `list.html` | S |
| 17 | **Hiện ngày tạo và ngày sửa** trên trang chi tiết và trang sửa (giờ địa phương). | `search.detail` | S |
| 18 | **Thùng rác trên giao diện:** xem ảnh đã xóa, khôi phục, xóa hẳn bản quá 30 ngày. Hiện phải vào thư mục, và thùng rác chỉ lớn dần. | trang mới, `images.py` | M |

## 4. Tính năng thêm mới

Xếp theo giá trị cho việc bán hàng hằng ngày.

| # | Tính năng | Ghi chú | Công |
|---|---|---|---|
| 19 | **Đăng nhập tối thiểu.** Một mật khẩu cho chủ, khóa các trang `/cau-hinh-*`, `/danh-muc`, `/he-thong`, xóa ảnh và ẩn mẫu. Nhân viên tra cứu và thêm không cần đăng nhập. | Cookie ký bằng `itsdangerous` hoặc `hmac` của stdlib; không cần bảng người dùng | M |
| 20 | **Nhật ký thay đổi.** Bảng `change_log(thời gian, mẫu, việc, giá trị cũ, giá trị mới, IP)`, hiện ở trang sửa. Trả lời câu "ai đổi giá mẫu này". | Một migration, ghi trong `update_product`, `delete_photo`, `set_hidden` | M |
| 21 | **Thẻ (tag) theo dịp:** Tết, khai trương, sinh nhật, chia buồn. Bảng `tag` và `product_tag` đã có trong schema, chưa có giao diện. Lọc theo thẻ ở Tra cứu và API. | Giúp nhân viên trả lời "có mẫu khai trương tầm 3 triệu không" | M |
| 22 | **Sửa giá hàng loạt.** Tick nhiều mẫu (đã có cơ chế tick), nhập giá mới hoặc tăng giảm theo phần trăm. | Cần cho đợt Tết | M |
| 23 | **Xuất CSV** danh sách mẫu (mã, tên, hoa, giá, số ảnh). | `csv` của stdlib, một đường dẫn | S |
| 24 | **HTTPS qua `tailscale serve`** để nút Gửi ảnh chạy trên điện thoại (Web Share cần HTTPS). | Việc cấu hình, gần như không có code. Làm sau mục 1 và 19 | S |
| 25 | **Gán mã ảnh cũ:** quét thư mục, gom nhóm trùng bằng dHash, màn hình gán mã. Bảng `pending_photo` đã có. | Đang chờ chủ cho biết ảnh cũ ở đâu, bao nhiêu | L |
| 26 | **Kho chậu:** nhập bảng giá, màn hình, chọn chậu cụ thể trong form hoa. Schema đã có. | Đang chờ trả lời câu hỏi 15 đến 18 trong `CONTEXT.md` | L |
| 27 | **API ghi cho Javis** (thêm mẫu, đổi giá). | Chỉ làm sau mục 19 và 20 | M |

## 5. Vận hành

| # | Việc | Công |
|---|---|---|
| 28 | **Sao lưu ảnh ra ngoài máy.** Rủi ro lớn nhất: `photos\` chỉ có một bản. Cài Drive for Desktop (việc của chủ), hoặc thêm một dòng `robocopy photos <ổ khác>\photos /MIR` vào `scripts\backup.bat`. | S |
| 29 | **Đưa code lên kho git riêng tư.** Hiện chưa có remote, và còn 13 file chưa commit (bố cục logo kiểu 5). | S |
| 30 | **Trang Hệ thống cảnh báo** khi ổ đĩa còn dưới 5 GB và khi ảnh trong DB thiếu file trên đĩa (kiểm tra toàn vẹn ảnh). | S |
| 31 | Xoay vòng `server.log` chỉ chạy lúc khởi động; server chạy lâu thì log lớn dần. Chưa gấp vì access log đã tắt. | - |
| 32 | Dọn schema: cột `collection.stamp_position`, `stamp_font_pct`, `stamp_margin_pct` không còn dùng. Để nguyên, ghi chú là đủ. | - |

## 6. Thứ tự đề xuất

1. **Đợt 1, sửa nhanh (khoảng nửa ngày):** mục 1, 2, 3, 4, 7, 9, 10, 11, 12, 28, 29.
2. **Đợt 2, an toàn và kiểm soát:** mục 19, 20, 6, 5, 24.
3. **Đợt 3, bán hàng:** mục 14, 15, 16, 21, 22, 23, 18.
4. **Chờ thông tin từ chủ:** mục 25, 26.

## 7. Không nên làm lúc này

- Chuyển sang React, tách frontend, hay đổi SQLite: quy mô 3 nhân viên, vài nghìn mẫu không cần.
- Chỉ mục tìm kiếm toàn văn, bộ đệm: tìm kiếm quét toàn bảng vẫn nhanh ở quy mô này. So ảnh trùng cũng quét toàn bảng; xem lại khi quá khoảng 20.000 ảnh.
- Tự động gửi qua Zalo cá nhân: vi phạm điều khoản, đã quyết định không làm.
- Đăng Facebook, R2: giai đoạn sau, giữ nguyên kế hoạch trong `CONTEXT.md` mục 7.
