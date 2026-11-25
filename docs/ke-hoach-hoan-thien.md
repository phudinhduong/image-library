# Kế hoạch hoàn thiện cho người dùng

> Rà soát ngày 2026-11-24, sau khi làm lại trang **Thêm mẫu** và **Sửa mẫu**. Cách rà: đọc code từng trang, đo tự động ở khổ điện thoại 375px (tràn ngang, cỡ chữ ô nhập, nút nhỏ), thử trực tiếp trên bản chạy thử với dữ liệu giả.
> Người dùng: 3 nhân viên tra ảnh và gửi khách (điện thoại là chính), chủ cửa hàng quản trị (máy tính và điện thoại).

## 1. Đã làm trong đợt này

| Việc | Ghi chú |
|---|---|
| Trang Thêm mẫu | Ảnh lên đầu (kéo thả, chụp, chọn nhiều), Gõ 1 dòng hoặc Điền từng ô, khóa nút Lưu, cảnh báo rời trang, thanh Lưu dính đáy |
| Trang Sửa mẫu | Cùng kiểu: ảnh lên đầu, kéo thả, nút chụp, loại chậu dạng nút, khóa nút Lưu, cảnh báo rời trang, nút Hủy |
| Giao diện sáng, tối | Nút **Giao diện** ở chân trang: Tự động (theo hệ thống), Sáng, Tối. Áp dụng trước khi vẽ trang nên không bị nháy |
| Lỗi giao diện điện thoại | Thanh menu làm trang trượt ngang, nút Đăng xuất xuống dòng, ô nhập dưới 16px làm iPhone tự phóng to, khối mã dài làm trang rộng ra |
| Cache | File tĩnh (JS, CSS) giờ luôn kiểm tra lại, nên nâng cấp xong nhân viên không còn chạy bản cũ |
| Tìm kiếm | Trên điện thoại không tự bật bàn phím khi mở trang tra cứu (máy tính vẫn tự đặt con trỏ) |

## 2. Việc nên làm, theo thứ tự

### A. Làm trước (ảnh hưởng hằng ngày, làm nhanh)

| # | Trang | Vấn đề | Đề xuất | Công sức |
|---|---|---|---|---|
| A1 | Mọi trang | ~~Chip đỏ sao lưu hiện cho cả nhân viên~~ **Xong 2026-11-25:** chỉ admin thấy, bấm vào tới trang Hệ thống | | |
| A2 | Tra cứu `/` | ~~Gõ xong phải bấm Enter~~ **Xong 2026-11-25:** tìm ngay khi gõ (250 ms), "Xem thêm" nối tiếp không tải lại, có báo "Đang tải…" | | |
| A3 | Tra cứu `/` | ~~Ô tick đè lên ảnh~~ **Xong 2026-11-25:** nút **☑ Chọn nhiều**, ô tick chỉ hiện khi bật | | |
| A4 | Chi tiết `/p/N` | ~~Phải kéo xuống mới thấy ảnh~~ **Xong 2026-11-25:** ba giá gọn và ảnh ngay đầu, thanh nút dính đáy (Chép mô tả, Gửi ảnh, Sửa, Gửi loạt) | | |
| A5 | Chi tiết `/p/N` | ~~Muốn xem mẫu kế tiếp phải quay lại~~ **Xong 2026-11-25:** nút ‹ Trước, Sau › và số thứ tự theo danh sách (tra cứu hoặc bảng) vừa xem | | |
| A6 | Đăng nhập | ~~Không có nút hiện mật khẩu~~ **Xong 2026-11-25:** nút Hiện/Ẩn; thông báo lỗi nói rõ sai 5 lần bị khóa 5 phút (không nói còn mấy lần, để không lộ tên đăng nhập có thật) | | |
| A7 | Thêm, Sửa | ~~Ảnh mất khi server báo lỗi~~ **Xong 2026-11-25:** ảnh tải lên ngay khi chọn (xem 3.1) | | |

### B. Làm sau (hoàn thiện)

| # | Trang | Đề xuất |
|---|---|---|
| B1 | **Xong:** Bảng trên điện thoại thành từng thẻ, ô tick to hơn (2026-11-25) |
| B2 | **Xong:** Gửi loạt: hiện "✓ đã chép lúc …" cho từng mẫu trong ngày, nút "Gửi lại lần trước" (2026-11-25) |
| B3 | **Xong:** Thêm mẫu: nút "Áp dụng cho tất cả ảnh", chạm góc ảnh để đặt mã (2026-11-25) |
| B4 | **Xong:** Thêm mẫu: nhớ thợ và loại chậu dùng gần nhất trên mỗi máy (2026-11-25) |
| B5 | **Xong:** Danh mục: nút ▲▼ đổi thứ tự (lưu theo thứ tự hàng), hỏi lại khi bỏ tick một mục đang có mẫu dùng (2026-11-25) |
| B6 | **Xong:** Thùng rác: bấm ảnh để xem lớn, tick nhiều ảnh rồi khôi phục một lần (2026-11-25) |
| B7 | **Xong:** Hệ thống: khối Tình trạng có chip màu cho sao lưu, ổ đĩa (đỏ khi còn dưới 10 GB), giờ máy chủ chạy (2026-11-25) |
| B8 | **Xong:** Menu gom mục quản trị vào nút Quản trị (2026-11-25) |
| B9 | **Xong:** Có "Bỏ qua tới nội dung" và nút Cỡ chữ (Vừa, Lớn, Rất lớn) ở chân trang (2026-11-25) |
| B10 | **Xong:** Hướng dẫn có mục Thêm vào màn hình chính (2026-11-25) |

### C. Hạ tầng (chặn một số tính năng, không phải giao diện)

| # | Việc | Vì sao |
|---|---|---|
| C1 | HTTPS qua `tailscale serve` | Nút "Gửi ảnh" (chia sẻ ảnh thật qua Zalo) chỉ chạy trên HTTPS; nút chụp ảnh trên một số điện thoại cũng cần |
| C2 | Sao lưu ra ngoài máy (Google Drive hoặc ổ ngoài) | Rủi ro lớn nhất còn lại: bản sao lưu cùng ổ đĩa với dữ liệu |
| C3 | IP cố định cho máy cửa hàng | Địa chỉ nhân viên đang dùng có thể đổi sau khi router khởi động lại |
| C4 | Gán mã cho ảnh cũ (nhập hàng loạt) | Đã nằm trong CONTEXT.md mục "Việc tiếp theo" |

## 3. Ghi chú thiết kế cho các việc lớn

### 3.1 Tải ảnh trước khi bấm Lưu (A7)

- Khi chọn hoặc kéo ảnh, trình duyệt gửi từng ảnh lên `POST /anh/tam` (đã có `/anh/kiem-tra` để kiểm tra trùng, có thể gộp). Server kiểm tra, lưu file tạm trong `data/tmp/` và trả về một mã.
- Form chỉ gửi danh sách mã. Bấm Lưu gần như tức thì, mất mạng giữa chừng không mất ảnh, lỗi form không làm mất ảnh.
- Cần dọn file tạm cũ hơn 24 giờ khi khởi động.
- **Đã làm (2026-11-25):** `POST /anh/tam` giữ ảnh trong `photos/_tmp/` và trả mã; form gửi mã, không gửi ảnh. Ảnh nào chưa lên được thì vẫn đi kèm form như cũ. Có lỗi thì trang hiện lại đúng các ảnh đã tải (`/anh/tam/<mã>`). File tạm quá 24 giờ tự xóa khi server khởi động và khi có ảnh mới.

### 3.2 Giao diện sáng, tối

- Màu nằm trong biến CSS ở đầu `app/static/app.css`. Chế độ tối dùng chung một bộ màu cho hai trường hợp: người dùng chọn Tối, hoặc để Tự động và hệ thống đang tối.
- Màu cố định còn lại chỉ nằm trên lớp phủ ảnh (nhãn mã, logo, khung chỉnh logo), cố ý không đổi theo giao diện.
- Thêm trang mới: dùng biến (`var(--card)`, `var(--line)`...), không viết màu cứng.

## 4. Cách kiểm tra mỗi đợt (đã dùng lần này)

1. `.venv\Scripts\python -W ignore::ResourceWarning -m unittest` phải qua hết.
2. Chạy bản thử trên dữ liệu tạm (cổng khác 8000, không đụng `data/`), mở ở khổ 375px, thử cả Sáng và Tối.
3. Đo tự động mỗi trang: `scrollWidth` bằng khổ màn hình, ô nhập từ 16px, nút bấm từ 36px.
