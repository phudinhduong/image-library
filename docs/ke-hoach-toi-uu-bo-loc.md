# Kế hoạch tối ưu bộ lọc (trang chủ `/`)

> Tiếp theo `docs/ke-hoach-toi-uu-tim-kiem.md`. Chủ trả lời ngày 2026-12-12.

## Hiện trạng trước khi sửa

- Bộ lọc gập trong nút "Bộ lọc": danh sách thả cho kiểu, mã hoa, chậu, thợ, màu, thẻ (**mỗi ô chỉ chọn một**); giá chậu từ/đến; số cây, số vòi (**đúng một số**); hiện cả mẫu ẩn.
- Lọc giá theo **giá chậu**, trong khi ô tìm (`dưới 500k`) theo **giá tham khảo**.
- Danh sách thả hiện mọi lựa chọn, kể cả lựa chọn cho ra 0 mẫu.
- Code đã lọc được theo ngày tạo và có ảnh nhưng giao diện chưa có ô.
- Có từ khóa thì kết quả xếp theo mức khớp, nhưng ô sắp xếp vẫn ghi "Mới nhất".

## Câu trả lời của chủ

| Câu | Trả lời |
|-----|---------|
| L1 | Ô lọc giá và sắp xếp theo giá dùng **giá tham khảo** |
| L2 | Mọi ô (kiểu, mã hoa, màu, chậu, thợ, thẻ, điều chỉnh giá) **chọn nhiều** được |
| L3 | Hiện số mẫu cạnh mỗi lựa chọn, ẩn lựa chọn 0 mẫu (trừ cái đang chọn) |
| L4 | Số cây, số vòi lọc theo **khoảng từ–đến**; gõ `5-10 cây` trong ô tìm cũng hiểu |
| L5 | Thêm ô: ngày tạo từ–đến, điều chỉnh giá (uốn cành, nhuộm...), "chưa có giá" |
| L6 | Hàng nút kiểu trồng luôn hiện dưới ô tìm |
| L7 | Sắp xếp: "Phù hợp nhất" khi có từ khóa, "Mới nhất", giá tăng/giảm, số cây, số vòi |
| L8 | Không nhớ bộ lọc khi mở lại trang |
| L9 | Nhiều giá trị trong một ô = **hoặc**; giữa các ô = **và** |
| L10 | Chọn nhiều bằng nút bấm bật/tắt |
| L11 | API Javis nhận nhiều giá trị (cách nhau dấu phẩy); trang `/bang` giữ như cũ |

## Việc làm

1. `search._filtered`: mọi ô nhận nhiều giá trị (danh sách hoặc chuỗi cách dấu phẩy), khoảng cây/vòi, lọc điều chỉnh giá.
2. `search.search`: giá tham khảo từ/đến, "chưa có giá", sắp xếp theo giá tham khảo, số cây, số vòi, "Mới nhất" riêng với "Phù hợp nhất".
3. `search.facets`: đếm số mẫu cho từng lựa chọn theo các lọc đang dùng (bỏ ô đang đếm).
4. Trang chủ: nút bật/tắt có số đếm, hàng nút kiểu trồng, ô ngày, chip từng giá trị, gõ live cập nhật cả số đếm.
5. Test cho từng phần.
