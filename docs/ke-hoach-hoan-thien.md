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
| B1 | Bảng `/bang` | Trên điện thoại: ẩn bớt cột mặc định (chỉ Mã, Hoa, Giá chậu), ô tick và nút nhỏ dưới 36px cần to lên |
| B2 | Gửi loạt `/gui-loat` | Nhớ lần gửi gần nhất; gửi xong hiện "đã chép" cho từng mẫu để biết mẫu nào đã gửi khách nào |
| B3 | Thêm mẫu | "Áp dụng vị trí mã, logo cho tất cả ảnh"; chạm góc ảnh để đặt mã |
| B4 | Thêm mẫu | Nhớ thợ và loại chậu dùng gần nhất làm mặc định (nhân viên thường nhập liền một lô cùng thợ) |
| B5 | Danh mục `/danh-muc` | Kéo thả đổi thứ tự; báo "đang có N mẫu dùng" trước khi ẩn một mục |
| B6 | Thùng rác | Xem ảnh lớn trước khi khôi phục; khôi phục nhiều ảnh một lúc |
| B7 | Hệ thống | Báo trạng thái sao lưu, dung lượng ổ đĩa, lần khởi động cuối bằng chữ dễ hiểu và có màu |
| B8 | Mọi trang | Tên trang trên thanh menu cho điện thoại: gom các mục quản trị vào một nút "Quản trị" thay vì cuộn ngang |
| B9 | Truy cập | Rà tương phản màu ở chế độ tối (chữ phụ trên nền thẻ), thêm "bỏ qua tới nội dung", cỡ chữ chỉnh được |
| B10 | Cài như app | Manifest đã có; thêm hướng dẫn "Thêm vào màn hình chính" ngay trong trang Hướng dẫn |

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
