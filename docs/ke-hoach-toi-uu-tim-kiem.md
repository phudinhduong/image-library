# Kế hoạch tối ưu tìm kiếm (để chủ trả lời)

> Cách dùng: đọc mục 1 và 2, rồi trả lời mục 3 ngay dưới mỗi câu (ghi `Trả lời: ...`). Câu nào không chắc thì để trống, AI dùng **mặc định** ghi trong câu.
> Sau khi có trả lời, AI làm theo thứ tự mục 4, mỗi bước có test, chỉ commit khi chủ đồng ý.

## 1. Hiện trạng (đã đọc code, 2026-12-12)

- Ô tìm ở trang `/` (gõ tới đâu ra tới đó, chờ 0,25 giây) và API `/api/v1/products?q=` cho AI Javis dùng **chung một hàm** `search._filtered` trong `app/search.py`.
- Cách tìm: cả chuỗi gõ vào, bỏ dấu (`leo lua` ra `Leo lũa`), phải **nằm nguyên vẹn trong một trường**: mã, mã cũ, kiểu trồng, mã hoa, màu hoa, loại chậu, nhà vườn, ghi chú.
- Kết quả xếp theo **mẫu mới nhất**, không theo mức độ khớp.
- Dữ liệu thật: 25 mẫu, 32 ảnh. **Tốc độ chưa phải vấn đề**; cách hiện tại chạy ổn tới vài nghìn mẫu.

## 2. Chỗ chưa tốt (thử được ngay)

| # | Gõ | Hiện tại | Lẽ ra |
|---|----|----------|-------|
| A | `V3 leo lũa` | 0 mẫu (không trường nào chứa cả câu) | Mẫu V3 kiểu leo lũa |
| B | `v3tc45` hoặc `V3 TC 45` | 0 mẫu (mã thật là `V3-TC-45001`, có gạch) | Ra `V3-TC-45001` |
| C | `V3-TC-45001` | Ra, nhưng lẫn giữa các mẫu khác nếu có, xếp theo ngày | Mẫu đúng mã lên **đầu** |
| D | `45` | Ra mọi mã có chữ số 45 ở bất kỳ đâu (cả STT, cả `145`) | Tùy câu 5 |
| E | `10 cây`, `2 vòi`, `dưới 500k` | 0 mẫu | Tùy câu 6 |
| F | tên nhãn (tag), ví dụ `tết` | Không tìm bằng chữ, chỉ lọc được qua ô Nhãn | Tùy câu 3 |
| G | ảnh rời (`/anh-roi`) | Không có trong tìm kiếm chính | Tùy câu 8 |
| H | gõ sai, ví dụ `V33` thay `V3`, `leo lủa` | 0 mẫu, không gợi ý | Tùy câu 7 |

## 3. Câu hỏi cho chủ

**Cách nhân viên tìm hằng ngày**

1. Nhân viên thường gõ gì nhất? Xếp thứ tự hoặc ghi ví dụ thật: mã đầy đủ khách gửi lại (`V3-TC-45001`), một phần mã, mã hoa (`V3`), kiểu (`leo lũa`), màu (`trắng`), số cây/vòi, giá, chữ trong ghi chú.
   Trả lời:
2. Nhiều chữ cách nhau (`V3 leo lũa trắng`) thì hiểu là **mẫu khớp tất cả các chữ** (A) hay **khớp chữ nào cũng được** (B)?
   Mặc định: A (càng gõ nhiều càng ít kết quả, giống Google). Trả lời:
3. Có cần tìm thêm theo **tên nhãn**, **tên hiển thị** (`Lan leo lũa – V3 ×3 – chậu Gốm sứ`) không? Có trường nào đang được tìm mà **không nên** (ví dụ ghi chú nội bộ làm ra kết quả nhiễu)?
   Mặc định: thêm nhãn, giữ các trường cũ. Trả lời:

**Mã sản phẩm**

4. Khách hay gửi lại mã theo kiểu nào: đúng mã, mã viết thường, mã thiếu gạch (`v3tc45001`), chỉ đuôi số (`45001`), hay ảnh chụp có mã? Mã cũ (`V3-45-TC-01`) còn ai gửi không?
   Mặc định: bỏ qua gạch, khoảng trắng, hoa thường khi so mã; mã cũ vẫn tìm được. Trả lời:
5. Gõ **chỉ một số** (`45`) thì nên hiểu là gì: (A) phần số trong mã, tức tổng vòi × 3; (B) số cây; (C) số vòi; (D) giá; (E) như hiện tại, chuỗi có số đó ở đâu cũng được?
   Mặc định: E, nhưng mẫu khớp đúng nhóm số lượng xếp lên trước. Trả lời:

**Hiểu câu tìm "tự nhiên"**

6. Có cần hiểu các cách gõ sau không (đánh dấu cái cần):
   - [ ] `10 cây` / `10c` → số cây = 10
   - [ ] `2 vòi` / `2v` → (2v là cây 2 vòi hay tổng 2 vòi?)
   - [ ] `dưới 500k`, `300-500k`, `1tr` → khoảng giá (giá chậu hay giá tham khảo?)
   - [ ] `ẩn` → hiện cả mẫu đã ẩn
   - [ ] khác: ...
   Mặc định: chưa làm (đã có ô lọc riêng cho những thứ này). Trả lời:
7. Gõ sai hoặc không ra kết quả thì muốn: (A) giữ như hiện tại, báo "không có mẫu nào" kèm mẹo; (B) gợi ý "Có phải bạn muốn tìm V3?"; (C) tự hiện kết quả gần đúng.
   Mặc định: B. Trả lời:

**Thứ tự kết quả và phạm vi**

8. Ảnh rời (`/anh-roi`) có cần hiện chung trong ô tìm ở trang chính không, hay tìm riêng ở trang ảnh rời là đủ?
   Mặc định: tìm riêng. Trả lời:
9. Khi có từ khóa, thứ tự mong muốn: khớp đúng mã → mã bắt đầu bằng chữ gõ → khớp mã hoa/kiểu → khớp ghi chú, trong cùng mức thì mẫu mới trước. Đồng ý không? Có muốn ưu tiên **mẫu có ảnh** hơn mẫu chưa có ảnh?
   Mặc định: đồng ý, ưu tiên mẫu có ảnh. Trả lời:
10. Có muốn **gợi ý khi đang gõ** (danh sách nhỏ dưới ô tìm: mã hoa, kiểu, nhãn khớp chữ đang gõ) không? Hay kết quả hiện ngay như bây giờ là đủ?
    Mặc định: không cần. Trả lời:

**Quy mô và API**

11. Dự kiến 1 đến 2 năm tới có bao nhiêu mẫu: dưới 1.000, vài nghìn, hay trên 10.000? (Quyết định có cần chỉ mục tìm kiếm riêng như SQLite FTS5 hay không.)
    Trả lời:
12. AI Javis gọi `/api/v1/products?q=` có nên **đổi cùng** cách tìm mới không, hay giữ nguyên để không làm Javis trả lời khác đi?
    Mặc định: đổi cùng (một hàm chung), ghi vào `/cau-hinh-api`. Trả lời:
13. Có muốn lưu **từ khóa nhân viên đã tìm mà không ra kết quả** (chỉ chủ xem) để biết nên thêm mã hoa, nhãn hay sửa cách tìm?
    Mặc định: không. Trả lời:

## 4. Kế hoạch (làm sau khi có trả lời)

| Bước | Việc | Giải quyết | Sửa ở đâu | Phụ thuộc câu |
|------|------|-----------|-----------|---------------|
| 1 | **Tách từ**: mỗi chữ phải khớp một trường nào đó | A | `search._filtered` | 2, 3 |
| 2 | **So mã bỏ gạch, khoảng trắng** (cả mã cũ) | B | `search._filtered` (hàm `fold` gọn thêm cho mã) | 4 |
| 3 | **Xếp theo mức khớp** khi có từ khóa, sắp xếp theo giá vẫn như cũ | C, D | `search.search`, `SORTS` | 5, 9 |
| 4 | Thêm nhãn (và trường khác nếu chọn) vào ô tìm | F | `search._filtered` | 3 |
| 5 | Gợi ý khi không ra kết quả ("Có phải ...") từ danh sách mã hoa, kiểu, màu, nhãn | H | `search.py`, `list.html` | 7 |
| 6 | Hiểu `10 cây`, `2v`, `dưới 500k`... và hiện thành chip lọc để nhân viên thấy máy hiểu thế nào | E | hàm mới `search.parse_query`, `main.home` | 6 |
| 7 | Ảnh rời trong tìm kiếm chính | G | `loose.py`, `list.html` | 8 |
| 8 | Chỉ mục FTS5 hoặc cột `search_text` tính sẵn | tốc độ | migration mới | 11 (chỉ khi > vài nghìn mẫu) |

- Bước 1 đến 4 là **việc chính**, nhỏ, gói trong `app/search.py`, làm một lượt. Bước 5 đến 7 tùy trả lời. Bước 8 **chưa cần** với 25 mẫu.
- Mỗi bước có test trong `tests/` với đúng các ví dụ ở bảng mục 2.
- Không thêm thư viện; không đổi schema cho bước 1 đến 6.

## 5. Chủ đã trả lời (2026-12-12)

| Câu | Trả lời |
|-----|---------|
| 1 | Nhân viên hay gõ: mã hoa, kiểu hoặc màu, số cây/vòi/giá (ít khi gõ mã đầy đủ) |
| 2 | Nhiều chữ: khớp **tất cả** các chữ |
| 3 | Thêm tìm theo tên nhãn, giữ các trường cũ |
| 4 | So mã bỏ qua gạch, khoảng trắng, hoa thường; mã cũ vẫn tìm được |
| 5 | Gõ một số: như cũ, mẫu đúng nhóm số lượng (tổng vòi × 3) lên đầu |
| 6 | Hiểu `10 cây`/`10c`, `6 vòi` (tổng vòi; `2v` vẫn là cây 2 vòi), `dưới 500k`/`300-500k`/`1tr`. **Không** làm từ `ẩn` |
| 6b | Giá trong câu tìm so với **giá tham khảo** (giá trên thẻ mẫu), không phải giá chậu |
| 7 | Không ra kết quả: gợi ý "Có phải bạn muốn tìm ...?" |
| 8 | Ảnh rời tìm riêng, không đưa vào trang chính |
| 9 | Xếp theo mức khớp, cùng mức thì mẫu có ảnh trước, rồi mẫu mới trước |
| 10 | Không cần gợi ý khi đang gõ |
| 11 | Vài nghìn mẫu trong 1 đến 2 năm: chưa cần FTS5, theo dõi tốc độ |
| 12 | API Javis đổi cùng cách tìm mới (ghi vào `/cau-hinh-api`) |
| 13 | Không lưu từ khóa tìm không ra |

**Việc sẽ làm:** bước 1 đến 6. Bỏ bước 7 (ảnh rời) và bước 8 (FTS5).

**Lưu ý kỹ thuật:** giá tham khảo được tính bằng Python (`pricing.compute`), không có sẵn trong DB, nên lọc `dưới 500k` phải tính giá cho mọi mẫu khớp rồi mới lọc và chia trang. Với vài nghìn mẫu vẫn nhanh. Ghi chú `ponytail:` chỗ này, chậm thì lưu giá tính sẵn vào bảng.
