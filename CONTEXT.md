# Kho ảnh chậu lan — Context & thiết kế (handoff)

> File này là **nguồn context duy nhất** để tiếp tục dự án ở session/máy khác.
> Session mới: đọc hết file này trước khi làm. Cập nhật mục **Trạng thái** và **Nhật ký quyết định** sau mỗi phiên.

Cập nhật lần cuối: 2026-11-20 (đăng nhập, vai trò, giá tham khảo: xem nhật ký cuối file) (đọc **mục 0** trước; các mục 1 đến 8 là thiết kế và bối cảnh, mục 10 là nhật ký quyết định theo thời gian)

---

## 0. Bàn giao nhanh (đọc trước)

**Trạng thái (2026-11-13).** Ứng dụng web đã chạy thật trên máy cửa hàng (Windows, thư mục `D:\image-library`), địa chỉ nhân viên `http://192.168.104.2:8000`, chạy qua tác vụ Windows `KhoAnhLan-Server`. Dữ liệu thật mới có 1 mẫu `V3-9-LL-01` và 1 ảnh (ảnh có thiệp tên khách nên đang là "chỉ nội bộ", chưa gửi khách được). Git: 3 commit, mới nhất `e5cb247`, chưa có remote. 144 test qua. Schema phiên bản 6 (`app/migrations/`). Logo và mã trên ảnh theo bố cục chỉnh kéo thả ở `/cau-hinh-anh` (mặc định kiểu 5, xem nhật ký 2026-11-16).

**Đã làm:** tra cứu và lọc (tìm không dấu được), chi tiết mẫu (chép mô tả, gửi ảnh), thêm mẫu (xem trước mã, cảnh báo ảnh trùng, góc đặt mã và logo từng ảnh), sửa mẫu và ảnh, tạo bản mới từ mẫu cũ, danh mục sửa được (`/danh-muc`), Gửi loạt (`/gui-loat`: tick nhiều mẫu, chép mô tả, ZIP), logo tùy chọn (`/cau-hinh-anh`), API chỉ đọc có khóa cho AI (`/api/v1`, cấu hình ở `/cau-hinh-api`), trang Hệ thống, hướng dẫn nhân viên trong app (`/huong-dan`), sao lưu hằng đêm, khôi phục, watchdog (script xong và đã thử tay).

**Cách làm việc ở repo này**
- Chạy test: `.venv\Scripts\python -W ignore::ResourceWarning -m unittest` (Python 3.13 bản Microsoft Store). Mọi thay đổi có test.
- Chạy tay server: `scripts\run_server.bat`. **Tắt server: `powershell -File scripts\stop_server.ps1`**, vì `Stop-ScheduledTask` không tắt tiến trình Python. Bật: `Start-ScheduledTask -TaskName KhoAnhLan-Server`.
- Đưa bản mới lên server thật: `scripts\backup.bat`, `stop_server.ps1`, `Start-ScheduledTask`, rồi kiểm tra `/healthz` và các trang. Schema tự nâng cấp khi khởi động.
- Quy ước: mã sản phẩm bất biến và không tái sử dụng; DB tên tiếng Anh, giao diện và tài liệu tiếng Việt; đổi schema bằng file `NNNN_*.sql` mới, không sửa file cũ; không cần thư viện mới nếu stdlib hoặc Pillow làm được.
- Khi sửa file bằng script qua shell: ghi script Python vào file rồi chạy (shell từng làm hỏng `\n` và `\b`, ví dụ `data\backups` thành ký tự điều khiển). Các đoạn trích dẫn có dấu gạch ngược nên đặt trong file, không trong heredoc.
- Dữ liệu thử: dùng bản sao trong thư mục tạm của session (cổng 8131, 8132...), không thử trên `data/`.

**Quy tắc làm việc với chủ dự án**
- AI **không tự chạy** script đổi cài đặt hệ thống (tác vụ nền, tường lửa, cài phần mềm). Viết `.bat` bấm đúp (tự xin quyền Admin, ghi `logs/install.log`), nhờ chủ chạy, rồi đọc log để kiểm tra bằng lệnh chỉ đọc.
- Chỉ commit khi chủ đồng ý. Không đưa `data/`, `photos/`, `samples/`, `logs/`, `.venv/` lên git. Không đọc thư mục Downloads ngoài file chủ chỉ định.
- Chủ muốn hướng dẫn **đơn giản, từng bước**, tiếng Việt, ví dụ cụ thể.

**Việc chủ dự án cần làm (đang chặn hoặc nên làm)**
1. Bấm đúp lại `scripts\cai_dat.bat` để đăng ký tác vụ **KhoAnhLan-Watchdog** (script đã xong và thử tay, chưa đăng ký).
2. **Tailscale** cho AI Javis (chạy ngoài cửa hàng, mạng Docker 172.18.x, không tới được LAN): cài ở máy cửa hàng và máy Javis, bấm đúp `scripts\cai_dat_tailscale.bat`, tạo khóa ở `/cau-hinh-api`. Hướng dẫn: `docs/huong-dan-tailscale.md`. Không mở cổng 8000 ra internet (web nhân viên chưa có đăng nhập).
3. **Sao lưu ra ngoài máy:** bản sao lưu đang nằm cùng ổ đĩa với dữ liệu. Cài Google Drive for Desktop (thư mục `photos\` và `data\backups\`, không đồng bộ trực tiếp `kho.db`) hoặc dùng ổ ngoài. Rủi ro lớn nhất còn lại.
4. IP cố định cho máy trong router (hiện `192.168.104.2` nhận tự động), Python từ python.org thay bản Store, cân nhắc cài với `-Hidden`.
5. Cho số liệu thật (mã hoa, vòi, số cây, chậu) của 2 mẫu TCDA cũ, hoặc bỏ chúng.
6. Kho chậu: giá trong file Nghĩa Hưng là giá nhập hay giá bán, file nguồn Word hay Excel (câu hỏi 15 đến 18).

**Việc tiếp theo cho AI, theo ưu tiên**
1. **Gán mã ảnh cũ** (`import_old_photos.py` + màn hình Gán mã, gom nhóm trùng bằng dHash): cần biết ảnh cũ nằm ở đâu và bao nhiêu.
2. **Kho chậu:** schema đã có (`pot_model`, `pot_price`, `pot_item`), chưa có dữ liệu, màn hình, hay chọn chậu cụ thể trong form hoa.
3. **HTTPS** qua `tailscale serve` để nút "Gửi ảnh" chạy trên điện thoại.
4. Góp ý chưa làm: nhật ký thay đổi hoặc đăng nhập, thùng rác khôi phục ảnh trên giao diện, cảnh báo hai người sửa cùng lúc, xóa hẳn mẫu nhập nhầm. Giai đoạn sau: đăng Facebook (R2 cho link ảnh công khai), website khách.

**Điều chưa rõ hoặc cần nhớ**
- Server từng tự tắt hai lần (log chỉ ghi `^C`), nguyên nhân chưa rõ, nghi cửa sổ thu nhỏ bị đóng; watchdog xử lý hậu quả. Chế độ mặc định chỉ tự bật khi có người đăng nhập Windows.
- Ảnh studio của chủ **đã có logo "Lan Hà Thành" sẵn**: logo tùy chọn mặc định là Không ghép (ghép thêm sẽ thành hai logo), dùng cho ảnh nhân viên chụp bằng điện thoại.
- Hệ số ×3 trong mã chỉ để giấu số lượng; mô tả gửi khách vẫn có số cây (chủ chọn giữ).
- Wifi cửa hàng đang là mạng Public và máy có card Radmin VPN: luật tường lửa chỉ áp cho card Wi-Fi và mạng con. Thời gian trong DB là UTC.
- Gửi Zalo: nhân viên kéo thả ảnh vào Zalo (chủ xác nhận đủ dùng); không tự động hóa tài khoản Zalo cá nhân.

**Tài liệu:** `README.md` (cài đặt, vận hành, các màn hình), `docs/huong-dan-nhan-vien.md` (hiển thị ở `/huong-dan`), `docs/huong-dan-tailscale.md`.

---

## 1. Bối cảnh

- Chủ dự án: công ty hoa tại Hà Nội, khoảng 10 nhân viên. Bán hoa thùng và chậu hoa cắm theo mẫu (chủ yếu **lan hồ điệp**). Khách liên hệ chủ yếu qua **Zalo**. Thương hiệu xuất hiện trên ảnh: logo "Lan Hà Thành".
- Chủ dự án **biết code**: được dùng Python, script, API, tự host.
- Mục tiêu tổng: một **kho ảnh chậu lan** gắn mã sản phẩm, dùng cho
  1. 3 nhân viên tra ảnh nhanh (điện thoại và máy tính) để gửi khách qua tin nhắn;
  2. (sau này) đăng bài lên **100 page Facebook** từ cùng kho ảnh.

## 2. Phạm vi hiện tại (đã chốt 2026-11-10)

**Giai đoạn 1: chạy nội bộ trên 1 máy tính.**
Hoàn thiện kho ảnh trước: **sắp xếp, thêm mới, tìm kiếm, web tra cứu**.

**Để sau:** đăng Facebook (Graph API), lưu trữ cloud (R2), website cho khách, chatbot Zalo.

## 3. Quy tắc mã sản phẩm (đã chốt)

**Cập nhật 2026-11-10 (thay quy tắc cũ `[Kiểu][Size]-[STT 4 số]`, ví dụ `TCDA-0001`).**

**Sửa lại 2026-11-10 (tôi từng hiểu sai "x3"):** số lượng trong mã = **tổng vòi (cành) × 3**, không phải số cây và không có chữ `x`.

Mã (từ 2026-11-25): `{hoa}-{kiểu trồng}-{số lượng}{STT 3 số}` viết liền. Ví dụ `V3-TC-45001`. Mã cũ `{hoa}-{số lượng}-{kiểu}-{STT 2 số}` (như `V3-45-TC-01`) **đã đổi hết sang mã mới ngày 2026-11-25** bằng `python -m app.recode` (đổi cả mã ảnh, tên file, vẽ lại mã trên ảnh; mã cũ giữ ở bảng `product_alias` để tìm và gửi loạt theo mã cũ vẫn ra). Làm lúc tắt server, tự sao lưu trước.

- `{hoa}`: một mã hoa duy nhất, ví dụ `V3`. Nếu **mọi** cây đều 2 vòi thì ghi `V3-2v`; nếu lẫn 1 vòi và 2 vòi của cùng một mã hoa thì ghi `V3` (chi tiết vòi xem bảng hoa).
- Chậu có **từ 2 mã hoa khác nhau trở lên** thì `{hoa}` = `MIX`: `MIX-45-TT-01`. Chi tiết từng loại hoa nằm ở bảng hoa và tên hiển thị, tìm theo mã hoa vẫn ra. Cách này cũng bỏ vấn đề thứ tự hoa trong mã.
- `{số lượng}` = **tổng vòi × hệ số 3**. Tổng vòi = SUM(số cây × số vòi) trên mọi dòng hoa. Ví dụ: V3 ×5 + A33 ×10 (đều 1 vòi) = 15 vòi → `45`; 3 cây V3 2 vòi = 6 vòi → `18` (`V3-2v-18-TC-01`); V3 ×5 + V3-2v ×3 = 11 vòi → `33`.
- Hệ số 3 là **tham số** (`qty_multiplier` của bộ ảnh, mặc định 3; trong Google Sheet nằm ở sheet Danh mục, ô J3), không hard-code.
- `{kiểu trồng}`: `TT` = Truyền thống, `TC` = Tiểu cảnh.
- **STT là bắt buộc**, vì 3 phần đầu không duy nhất: hai chậu cùng `V3-45-TC` (khác chậu, khác ảnh) sẽ trùng mã nếu bỏ STT. STT đếm **riêng cho từng nhóm** `{hoa}-{số lượng}-{kiểu}` (gọi là *group_key*). Nhóm `MIX-…` sẽ có nhiều mã nhất; vượt 99 thì STT tự dài ra 3 chữ số.
- **Đã cấp mã thì không đổi, không tái sử dụng.** Chậu đổi hoa hoặc số cây thì tạo mã mới; mã cũ được ẩn (`hidden`) chứ không xóa.
- Có thêm **ID số nội bộ** tự tăng làm khóa chính. Mã là khóa để con người đọc. URL và liên kết dùng ID, không dùng mã (mã có ký tự `+`).
- Bỏ **size** khỏi mã và khỏi mô hình dữ liệu (mã hoa đã ngầm xác định). Cần thì thêm lại như một cột tùy chọn.
- Mã cũ `TCDA-0001`, `TCDA-0002` của 2 mẫu đầu ngừng dùng; lưu vào ghi chú để truy vết.

### Danh mục

| Trường | Mã → Tên |
|---|---|
| Kiểu trồng (trước là "Kiểu cắm") | TT = Truyền thống · TC = Tiểu cảnh · LL = Leo lũa (thêm 2026-11-11, migration 0003) |
| Mã hoa (giống) | V3 · 89195 · A33 · HPT … (thay cho "Màu"; danh mục mở, tự thêm; mã nhập tự do, chuẩn hóa chữ hoa) |
| Loại chậu | BT = Bát Tràng · CP = Composite khảm trai · GS = Gốm sứ khác · NH = Nhựa · GO = Gỗ / lũa / giỏ |

Danh mục phải **thêm được giá trị mới**, không hard-code.

### Số cây và số cành

**Cập nhật 2026-11-10: thay "màu" bằng "mã hoa", một chậu có thể có nhiều mã hoa.**

- Một chậu gồm **nhiều dòng hoa**. Mỗi dòng: `mã hoa` + `số vòi` (1 hoặc 2) + `số cây`. Mã hoa gõ không kèm vòi: `V3`; cây 2 vòi ghi `V3-2v`, cây 1 vòi ghi `V3`.
- Ví dụ:
  - Chậu chỉ có V3, 10 cây (1 vòi): 1 dòng `V3 × 10`.
  - Chậu có 2 loại: `V3 × 5` + `A33 × 10` (2 dòng).
  - Chậu V3 gồm 5 cây 1 vòi + 3 cây 2 vòi: 2 dòng `V3 × 5` và `V3-2v × 3`.
- **Số cây tổng** và **tổng vòi (cành)** tự tính từ các dòng, không nhập tay, không còn cột `co_cau_canh`. Với ví dụ trên: 8 cây, 11 vòi.
- Mã sản phẩm chứa mã hoa và số lượng (= tổng vòi × 3, xem trên). Số cây và vòi từng loại được lưu ở bảng chi tiết hoa.
- Lưu `flower_code` và `spikes` tách riêng (không lưu chuỗi `V3-2v` làm khóa), để lọc theo giống hoa gom được cả 1 vòi lẫn 2 vòi. Chuỗi `V3-2v` chỉ là cách hiển thị.

### Tên hiển thị (tự sinh)

`Lan {kiểu trồng} – {danh sách hoa}[ – chậu {chậu}]`, danh sách hoa dạng `V3 ×5, V3-2v ×3, A33 ×10` (mã hoa, số cây).
Ví dụ: `Lan truyền thống – V3 ×5, A33 ×10 – chậu Bát Tràng`

## 4. Quy tắc ảnh (đã chốt)

- Tên file: `<MÃ>_<số ảnh>.<ext>`, ví dụ `V3-45-TC-01_1.jpg`, `V3-45-TC-01_2.jpg`. **Ảnh `_1` là ảnh chính.** Mã có ký tự `+` (nhiều hoa) vẫn hợp lệ làm tên file trên Windows.
- **Mã hiển thị trên ảnh**, chèn thủ công trước, tự động sau. Quy cách:
  - Góc **dưới bên phải**, cách mép khoảng 3,5% cạnh ngắn.
  - Chữ trắng, đậm, có viền hoặc bóng tối. Chiều cao chữ khoảng 4–5% chiều cao ảnh.
  - **Không che logo** "Lan Hà Thành" (logo thường nằm phía trên giữa hoặc trên phải).
- Giữ 2 bản: **Gốc** (chỉ đổi tên, không sửa) và **Có mã** (gửi khách, cạnh dài 1600 px, JPG chất lượng 85).
- Xóa EXIF ở bản Có mã (có thể chứa GPS). Xoay theo EXIF trước khi xóa. Chuyển HEIC sang JPG, chuyển về sRGB.
- **Ảnh có thiệp hoặc tên khách** (ví dụ thiệp sinh nhật ghi tên): chỉ dùng nội bộ. Không gửi khách khác, không đăng. Cần cờ `shareable` (được gửi khách) và `postable` (được đăng) trên từng ảnh.
- Ảnh cũ cần **gán mã lại toàn bộ**, đổi tên theo mã. Ảnh tải từ Zalo hay trùng hoặc bị nén, nên cần phát hiện trùng (perceptual hash) và giữ bản phân giải cao nhất.

## 4b. Bộ ảnh (collection) và quy tắc riêng (thêm 2026-11-10)

Sẽ có nhiều **bộ ảnh** với quy tắc khác nhau (ví dụ: lan hồ điệp, hoa thùng, ảnh khách hàng, ảnh sự kiện… — **chưa chốt danh sách, chờ chủ dự án liệt kê**). Mục 3 và 4 ở trên là quy tắc của bộ **`lan`** (mặc định).

**Nguyên tắc: quy tắc là dữ liệu, không hard-code.** Mỗi sản phẩm thuộc đúng 1 bộ. Bộ nào cũng đi qua cùng một pipeline (nhập → chuẩn hóa → đặt tên → chèn mã → thumbnail → hash). Chỉ các tham số thay đổi theo bộ.

Tham số quy tắc của một bộ (cột trong bảng `collection`; mỗi cột có giá trị mặc định trong schema, bộ mới chỉ ghi phần khác):

| Tham số | Ý nghĩa | Mặc định (bộ `lan`) |
|---|---|---|
| `code` | Mã ngắn của bộ, `lan` | |
| `code_template` | Mẫu sinh mã. Đuôi `-{seq}` được đếm riêng theo phần đứng trước nó; mẫu không có `{seq}` thì mã phải tự duy nhất | `{flower}-{style}-{qty}{seq:03d}` |
| `qty_multiplier` | Hệ số nhân vào tổng vòi để ra `{qty}` | 3 |
| `stamp_enabled` | Có chèn mã lên ảnh không | 1 |
| `stamp_position`, `stamp_font_pct`, `stamp_margin_pct` | Vị trí, cỡ chữ, lề của mã | dưới phải, 4–5%, 3,5% |
| `long_edge_px`, `jpeg_quality` | Cỡ và chất lượng bản Có mã | 1600, 85 |
| `strip_exif` | Xóa EXIF ở bản Có mã | 1 |
| `default_shareable`, `default_postable` | Giá trị mặc định khi cờ trên ảnh để NULL | 1, 1 |
| `price_visibility` | Hiện giá cho nhân viên: `none` / `retail` / `all` | `retail` |
| `attributes` | Danh sách trường form của bộ (JSON) | kiểu trồng, các dòng hoa, loại chậu, chậu cụ thể, giá lẻ, giá sỉ, ghi chú |
| `photo_dir` | Thư mục ảnh | `photos/<code>/...` |

**Cách xử lý trong code**
- `images.py` nhận một object `rules` thay vì hằng số. Đổi quy tắc = sửa một dòng trong `collection`, rồi chạy `regenerate_stamped.py --collection <code>` để sinh lại (bỏ qua `manual_stamp = 1`).
- Sinh mã: `code_template` quyết định; bộ `lan` theo quy tắc mục 3. Bộ mới có thể dùng mã đơn giản hơn, ví dụ `HT-{seq:04d}` (STT chung cả bộ, vì phần đứng trước `-{seq}` rỗng).
- Form Thêm mới và bộ lọc Tra cứu đọc `attributes` của bộ để hiện đúng trường. Tra cứu có bộ lọc theo bộ.
- Quy tắc ngoại lệ **trên từng ảnh** vẫn dùng cờ `shareable`, `postable`, `manual_stamp` (ghi đè quy tắc của bộ).
- Chỉ làm bộ `lan` trước nhưng schema đã có `collection`, để thêm bộ sau là thêm dữ liệu, không sửa code.
- Quy tắc nào **không biểu diễn được bằng tham số** (ví dụ bố cục chèn mã khác hẳn, ghép logo riêng) thì viết một hàm riêng trong `images.py`, đăng ký theo `ma_bo`. Chỉ làm khi có yêu cầu thật.

## 5. Kiến trúc giai đoạn 1 (đã triển khai; xem mục 0)

| Thành phần | Lựa chọn |
|---|---|
| Ngôn ngữ | Python 3.11+ |
| Web | FastAPI (hoặc Flask) + template HTML đơn giản (Jinja2 + HTMX hoặc JS thuần), giao diện ưu tiên điện thoại |
| Dữ liệu | **SQLite**, một file `data/kho.db` |
| Ảnh | Thư mục trên ổ máy, phẳng (không chia thư mục con theo nhóm mã, vì số nhóm sẽ rất nhiều): `photos/goc/`, `photos/co_ma/`, `photos/thumb/` |
| Xử lý ảnh | Pillow, pillow-heif. Hash chống trùng là dHash 64-bit tự viết trong `images.py` (không dùng `imagehash` vì kéo theo numpy/scipy) |
| Sao lưu | Thư mục `photos/` và `data/` đồng bộ lên Google Drive bằng Google Drive for Desktop |
| Truy cập | Nhân viên dùng chung wifi cửa hàng: `http://<IP máy>:8000` |
| HTTPS (cho nút Chia sẻ trên điện thoại) | Web Share API chỉ chạy trên HTTPS. Phương án: Tailscale (HTTPS miễn phí, truy cập được cả khi ra ngoài) hoặc mkcert. Không có HTTPS thì nhân viên nhấn giữ ảnh để lưu rồi gửi |

**Chưa biết:** máy chủ chạy Windows hay macOS. Cần hỏi trước khi viết script cài đặt.

### Mô hình dữ liệu (SQLite)

Tên bảng và cột trong DB dùng tiếng Anh (snake_case). Giao diện và tài liệu vẫn tiếng Việt.

**Nguồn sự thật của schema là [app/migrations/0001_init.sql](app/migrations/0001_init.sql)** (cấu trúc) và [0002_seed.sql](app/migrations/0002_seed.sql) (dữ liệu khởi tạo). Không chép lại SQL ở đây để tài liệu khỏi lệch với code. Đổi schema = thêm file `NNNN_*.sql` mới, không sửa file đã phát hành. `python -m app.db` tạo hoặc nâng cấp `data/kho.db`; phiên bản lưu ở `PRAGMA user_version`.

### Kiến trúc DB (linh động theo 4 lớp)

| Lớp | Bảng | Việc | Thêm trường hợp mới thì |
|---|---|---|---|
| Danh mục | `category(kind, code, name, parent_code, meta)` | Mọi danh mục dùng một bảng: kiểu trồng, loại chậu, họ chậu, bề mặt, họa tiết, bảng giá. `parent_code` nối cấp con với cấp cha (họa tiết → bề mặt) | Thêm dòng, không đổi schema |
| Bộ ảnh | `collection` | Quy tắc riêng của từng bộ: mẫu mã (`code_template`), hệ số số lượng, chèn mã, cỡ ảnh, cờ mặc định, hiện giá. Cột có giá trị mặc định ngay trong schema; bộ mới chỉ ghi phần khác | Thêm 1 dòng |
| Món hàng | `product` (+ `group_counter`, `tag`, `photo`) | Mọi thứ có mã và có ảnh đều là `product`. Mã sinh từ `code_template`; đuôi `-{seq}` được đếm riêng theo tiền tố, không bao giờ tái sử dụng. Thuộc tính lẻ của bộ chưa có bảng riêng nằm ở `attrs` (JSON) | Dùng `attrs`, hoặc thêm bảng mở rộng |
| Mở rộng theo bộ | `product_flower` (bộ `lan`); `pot_model`, `pot_price`, `pot_item` (bộ `pot`) | Dữ liệu có cấu trúc riêng. Khóa chính bảng mở rộng là `product_id` hoặc nối về `product.id` | Thêm bảng mới, nối về `product` |

Các quyết định đáng nhớ:
- **Bộ `lan`:** mã `{flower}-{style}-{qty}{seq:03d}` (migration 0012; mã cũ đổi bằng `app/recode.py`, migration 0013 tạo `product_alias`). `qty` = tổng vòi × `collection.qty_multiplier` (3). Mã hoa chỉ gồm chữ và số (ràng buộc CHECK), vì `-` và `_` là dấu phân cách trong mã và tên file. Tổng cây/vòi tính bằng view `product_totals`, không lưu.
- **Bộ `pot`:** mã `{model}-{finish}-{pattern}`, không có STT vì tổ hợp đã duy nhất. Giá nằm ở ma trận `pot_price(model × finish × price_list)` với `status` là `price` / `contact` ("Liên hệ") / `unavailable` ("Không làm"). Nhiều bảng giá (giá nhập, giá bán) cùng tồn tại nhờ cột `price_list`.
- **Chậu hoa nối chậu:** `product.pot_type` (loại chậu thô, luôn có thể điền) và `product.pot_product_id` (chậu cụ thể trong kho chậu, tùy chọn).
- **Ẩn thay vì xóa:** `product.hidden = 1`; mã vẫn bị giữ chỗ.
- **Cờ ảnh:** `photo.shareable` / `postable` để NULL nghĩa là dùng mặc định của bộ; đặt 0/1 để ghi đè cho riêng ảnh đó.
- **Chưa có** bảng người dùng và vai trò (thêm cùng chức năng đăng nhập), bảng `page` / `post_plan` / `post_log` cho đăng Facebook (giai đoạn sau).
- Kiểm tra giá trị danh mục (style, pot_type, finish…) nằm ở `app/db.py`, vì khóa ngoại SQLite không trỏ được vào cặp (kind, code).

Sinh mã chạy trong **một transaction** (`BEGIN IMMEDIATE`): đếm, chèn `product` và các dòng hoa cùng lúc. Lỗi ở bất kỳ bước nào thì bộ đếm cũng quay lại (đã có test).

Sửa số cây hoặc loại hoa của một sản phẩm đã có = **tạo sản phẩm mới** (mã mới), sản phẩm cũ `hidden = 1`.

### Chức năng giai đoạn 1

**A. Thêm mới** (nhân viên nhập liệu hoặc chủ)
- Form: chọn kiểu trồng, chậu từ danh mục; thêm các **dòng hoa** (mã hoa, số vòi 1/2, số cây; bấm "+ thêm loại hoa"); giá lẻ, giá sỉ (không bắt buộc), ghi chú.
- Tải 1 hoặc nhiều ảnh (kéo thả, hoặc chụp từ điện thoại). Hệ thống sinh mã, đổi tên, lưu Gốc, sinh bản Có mã và thumbnail.
- Đánh dấu ảnh nào là ảnh chính, ảnh nào không được gửi khách.

**B. Sắp xếp và gán mã ảnh cũ**
- Lệnh `import` quét một thư mục ảnh cũ: tính hash, đưa vào `anh_cho_gan`, gom nhóm nghi trùng.
- Màn hình "Gán mã": hiện từng ảnh hoặc nhóm trùng. Chọn mã có sẵn hoặc tạo sản phẩm mới ngay tại đó, chọn số ảnh, bấm Lưu. Hệ thống tự đổi tên, chép vào Gốc và sinh bản Có mã.
- Không xóa file gốc cũ. Chỉ chép sang, ghi `ten_file_cu`.

**C. Tìm kiếm và tra cứu** (3 nhân viên)
- Ô tìm theo mã, gõ một phần cũng được (`V3`, `45`, `TC`, `V3-45`). Ô tìm khớp cả mã hoa của mọi dòng hoa (tìm `A33` ra cả chậu `MIX-45-TT-01` có A33).
- Lọc theo kiểu trồng, mã hoa, số cây, số vòi, chậu, khoảng giá.
- Lưới thumbnail. Bấm vào xem chi tiết: mọi ảnh của mã, tên hiển thị, giá lẻ.
- Nút **Gửi**: dùng Web Share API kèm file ảnh Có mã (cần HTTPS). Trên máy tính thì chép ảnh vào clipboard để dán vào Zalo PC. Nút **Chép mô tả**: tên hiển thị + giá + mã.
- Chỉ hiện ảnh có `shareable = 1` và sản phẩm `hidden = 0`. Không còn giá vốn. **Không hiện giá sỉ** cho vai trò nhân viên (chờ chủ xác nhận); giá lẻ và giá sỉ đều có thể trống.

**D. Quản trị**
- Sửa sản phẩm. Không cho sửa `code`; nếu đổi kiểu trồng, loại hoa hoặc số cây thì phải tạo sản phẩm mới (mã mới), sản phẩm cũ `hidden = 1`. Sửa chậu, giá, ghi chú, cờ ảnh thì được.
- Sửa danh mục.
- Sinh lại bản Có mã khi đổi mẫu chèn (bỏ qua ảnh `co_ma_thu_cong = 1`).
- Xuất CSV hoặc Google Sheet (tùy chọn).

**Phân quyền tối thiểu:** 2 vai trò, `admin` (chủ) và `nhan_vien` (tra cứu, có thể thêm ảnh). Đăng nhập đơn giản bằng mật khẩu, session cookie.

### Cấu trúc repo (thực tế)

```
D:\image-library\
├── CONTEXT.md            ← file này
├── README.md             ← cài đặt, vận hành, các màn hình
├── requirements.txt / requirements-dev.txt
├── app/
│   ├── main.py           ← FastAPI: mọi đường dẫn
│   ├── db.py             ← SQLite, migrate, sinh mã, sao lưu, khôi phục
│   ├── migrations/       ← 0001 đến 0006 (nguồn sự thật của schema)
│   ├── images.py         ← chuẩn hóa, chèn mã, logo, thumbnail, hash, vẽ lại
│   ├── search.py         ← truy vấn tra cứu, dữ liệu mẫu
│   ├── entry.py          ← đọc và kiểm tra form, lưu ảnh tạm
│   ├── catalog.py, batch.py, api.py, settings.py, system.py, rerender.py
│   ├── templates/, static/
├── scripts/              ← run_server.bat, backup.bat, khoi_phuc.bat, stop_server.ps1, watchdog.ps1,
│                           install_tasks.ps1 + cai_dat.bat, allow_tailscale.ps1 + cai_dat_tailscale.bat
├── tests/                ← unittest, 138 test
├── docs/                 ← hướng dẫn nhân viên, hướng dẫn Tailscale
├── data/                 ← (gitignore) kho.db, backups/
├── photos/               ← (gitignore) goc/, co_ma/, thumb/, _assets/logo.png, _trash/
└── samples/, logs/, .venv/   ← (gitignore)
```

`data/` và `photos/` **không commit** vì chứa ảnh khách và dữ liệu giá.

## 6. Tài sản có từ trước khi viết code (Drive, Google Sheet)

**Google Drive** (tài khoản chủ dự án), thư mục `Chậu-hoa-demo`:
- Folder ID `1wbnSO_5VnwxPdqhvImwfl3kmd-Ot3ovh`
- Trong đó:
  - `Gốc/TCDA/`: `TCDA-0001_1.jpg`, `TCDA-0001_2.jpg`, `TCDA-0002_1.jpg` (bản chép từ 3 ảnh gốc, đã đổi tên)
  - `Có mã/TCDA/`: chủ dự án tự kéo 3 ảnh đã chèn mã vào (chưa xác nhận đã làm)
  - 3 ảnh gốc tên dài từ Zalo, vẫn giữ nguyên, chờ xóa
  - Google Sheet **"Bảng mã chậu lan"**: ID `1abRijWEC5irrW-0cToNuHygaayRn9zak9I-aPpspadY`. Có 4 sheet: Sản phẩm, Đổi tên ảnh cũ, Danh mục, Hướng dẫn. Mã sinh bằng công thức `COUNTIFS`, nên **sẽ nhảy mã nếu xóa hoặc sắp xếp dòng**. Đây là lý do chuyển sang SQLite với bộ đếm riêng.

**2 sản phẩm mẫu** (thông tin ước lượng từ ảnh, **chờ chủ xác nhận**):

| Mã | Mô tả | Ảnh |
|---|---|---|
| TCDA-0001 | Tiểu cảnh lan hồng trên lũa gỗ, sen đá, dương xỉ. Ước lượng 3 cây 3 cành, chậu gỗ/lũa | _1 có logo (ảnh chính); _2 có thiệp sinh nhật tên khách → **chỉ nội bộ** |
| TCDA-0002 | Chậu Tết lớn, lan tím đậm + cam, lũa, đèn lồng. Ước lượng 10 cây 12 cành, chậu gốm | _1 có logo |

**File Excel mẫu** `Ma_chau_lan.xlsx` / `Bang_ma_chau_lan.xlsx`: bản offline của Sheet, đã gửi cho chủ dự án.

**Tài liệu thiết kế đầy đủ** (gồm kiến trúc, đăng 100 page, rủi ro): Claude Doc "Kho ảnh chậu lan – Yêu cầu & thiết kế kỹ thuật" — https://claude.ai/artifact/PP2jMYSqimtNnS2wj7UtrX . Doc này viết trước khi chốt "chạy nội bộ trước". Phần đăng bài trong đó vẫn đúng cho giai đoạn sau.

## 7. Giai đoạn sau (đã phân tích, chưa làm)

### Đăng 100 page Facebook
- Hướng chọn: **script Python riêng qua Graph API**. Meta Business Suite không chắc đăng được một bài lên nhiều page cùng lúc. Công cụ lên lịch bên thứ ba tính phí theo số page, 100 page rất đắt.
- Cơ chế: Meta app, chủ là admin app và admin các page → quyền `pages_manage_posts`, `pages_read_engagement` → Page access token từ `/me/accounts` → `POST /{page_id}/photos` với `url` ảnh công khai. Bài nhiều ảnh: đăng ảnh ở chế độ chưa công khai, rồi gộp vào `/{page_id}/feed` với `attached_media`.
- Chống bị coi là spam: rải 100 page ra vài giờ với khoảng cách ngẫu nhiên, 5–10 biến thể caption, xoay ảnh và thứ tự ảnh, không đăng lại ảnh trên cùng page trong N ngày, chạy thử 5–10 page trước.
- Rủi ro cần kiểm chứng trước: App ở chế độ Development có đăng được không, hay phải qua App Review hoặc xác minh doanh nghiệp. Token bị thu hồi khi đổi mật khẩu.
- Cần thêm bảng `page`, `ke_hoach_dang`, `nhat_ky_dang`. **Không lưu token trong DB hay Sheet**, chỉ để trong secret hoặc env.
- Ảnh đăng: biến thể 1080×1350 (dọc) và 1080×1080 (vuông) có mã và logo. Khung dùng nền mờ hoặc nền trơn, không cắt mất cành hoa.

### Lưu trữ cloud: R2 và Cloudinary (đã so sánh 2026-11-10)
- Chỉ cần khi Facebook phải tải ảnh qua URL công khai. **Giai đoạn 1 không cần.**
- **Cloudflare R2**: miễn phí 10 GB lưu trữ, 1 triệu lượt ghi, 10 triệu lượt đọc mỗi tháng, **băng thông tải ra miễn phí**. Vượt gói: $0,015/GB/tháng. Không có xử lý ảnh, phải tự làm bằng script.
- **Cloudinary**: Free 25 credit/tháng (1 credit = 1 GB lưu trữ, hoặc 1 GB băng thông, hoặc 1.000 biến thể). Plus $99/tháng cho 225 credit. Vượt gói thì bị khóa dần, Free và Plus không có giá trả thêm theo lượng.
- Ước tính quy mô (1.000 mã × 3 ảnh, 100 page): R2 khoảng $0/tháng; Cloudinary khoảng 33 credit/tháng, tức phải lên Plus $99.
- **Đề xuất: R2 + script tự sinh biến thể.**
- Nguồn: https://developers.cloudflare.com/r2/pricing/ · https://developers.cloudflare.com/images/pricing/ · https://cloudinary.com/documentation/pricing.md

## 8. Câu hỏi mở (cần chủ dự án trả lời)

1. Máy chạy giai đoạn 1 là **Windows hay macOS**?
2. Ảnh cũ đang ở đâu (ổ máy, điện thoại, Zalo, Drive) và **khoảng bao nhiêu ảnh**?
3. Nhân viên có được thấy **giá sỉ** không? (Đề xuất: chỉ thấy giá lẻ.)
4. ~~Định nghĩa "1 cành"~~ → đã thay bằng "số vòi" (1v / 2v) theo từng mã hoa. Còn cần: hai tiền tố viết hoa/thường của mã hoa (V3 = v3?) có coi là một không? (đề xuất: chuẩn hóa chữ hoa)
5. ~~Có cần đăng nhập không?~~ → **Chưa cần** (2026-11-11): nội bộ, ai trong wifi cửa hàng cũng vào được.
6. HTTPS cho nút Gửi trên điện thoại: dùng **Tailscale** hay chấp nhận nhấn giữ để lưu ảnh?
7. **Cho biết mã hoa, số vòi, số cây thật** của 2 mẫu đầu (mã cũ TCDA-0001, TCDA-0002), cùng loại chậu và giá. Trong Google Sheet hai dòng này đang để trống phần hoa nên chưa có mã mới.
12. "Kiểu trồng" có đúng là "Kiểu cắm" cũ (Truyền thống / Tiểu cảnh) không?
13. Bỏ hẳn **size** khỏi mã và dữ liệu có đúng ý không? (Đã bỏ, thêm lại được như cột tùy chọn.)
15. **Kho chậu:** giá trong 2 file bảng giá Nghĩa Hưng là giá nhập hay giá bán? Nhân viên có được thấy không? (DB đã có `price_list` `supplier` / `retail` để chứa cả hai.)
16. File nguồn để nhập kho chậu: Word hay Excel (thư mục `Downloads\update chau` còn các file `.xlsx`)?
17. Họa tiết có dùng chung giữa các kiểu chậu không, hay chỉ những tổ hợp có ảnh mẫu mới bán?
19. ~~Nút **Chép mô tả** lộ số cây~~ → **chủ dự án chọn giữ nguyên** (2026-11-11): mô tả gửi khách vẫn có số cây từng loại hoa (`V3 ×3`); hệ số ×3 chỉ áp cho mã hiển thị trên ảnh.
18. Ngoài Nghĩa Hưng còn nhà cung cấp chậu khác không? Dữ liệu cần kiểm: Bát đôn 120 khảm hình loại 2 rẻ hơn loại 1; Bom 90 rẻ hơn Bom 85; họa tiết "Cá tung" và "Tam giác" không có trong danh sách bóng kính; nhiều mẫu khảm hình thiếu tên chậu.
14. ~~Thứ tự hoa trong mã~~ → đã giải quyết bằng `MIX` (không còn nhiều mã hoa trong một mã).
8. File logo PNG nền trong. Ảnh hiện có đã có logo, có cần đóng thêm lần nữa không?
9. (Giai đoạn đăng bài) 100 page có cùng một tài khoản admin hoặc cùng Business portfolio không? Có chia nhóm page không? Nhịp đăng mong muốn?

10. **Các bộ ảnh khác là gì?** Liệt kê từng bộ và chỉ ra điểm khác so với bộ `lan`: cách đặt mã, có chèn mã không, vị trí/kiểu chèn, logo, kích thước xuất, ai được xem/gửi/đăng, thuộc tính cần nhập, có hiện giá không.
11. Một sản phẩm có thể thuộc nhiều bộ không (ví dụ vừa "lan" vừa "khuyến mãi")? Đề xuất: không, dùng thẻ (tag) cho nhu cầu đó.

## 9. Việc tiếp theo

- [ ] Câu hỏi mở còn lại: 2 (ảnh cũ ở đâu, bao nhiêu), 3 (giá sỉ cho nhân viên), 6 (HTTPS), 7, 10, 11, 15 đến 18
- [ ] Chủ dự án liệt kê các bộ ảnh và quy tắc riêng (câu hỏi 10, 11)
- [x] Khởi tạo project Python (xong 2026-11-10)
- [x] `db.py`: schema, seed danh mục, hàm sinh mã có transaction, test (xong 2026-11-10; chạy test: `python -m unittest`; tạo DB: `python -m app.db`)
- [ ] Kho chậu: script nhập `pot_model`, `pot_price`, họa tiết từ bảng giá Nghĩa Hưng (chờ trả lời câu 15–18)
- [x] `images.py`: chuẩn hóa ảnh (EXIF, HEIC, sRGB), chèn mã theo quy cách mục 4, thumbnail, dHash, `add_photo` ghi vào bảng `photo` (xong 2026-11-11, 10 test với ảnh tổng hợp). Đã thử trên 3 ảnh thật (2026-11-11, trong `samples/`, gitignore): cỡ chữ 4,5% đọc rõ trên cả nền sáng lẫn nền đen, logo "Lan Hà Thành" nằm giữa hoặc trên phải nên không bị đè; ảnh có profile màu chuyển sRGB không lỗi. Ảnh `_2` của TCDA-0001 có thiệp tên khách: khi nhập chính thức phải đặt `shareable = 0`, `postable = 0`
- [x] Môi trường: `python -m venv .venv`, `.venv\Scripts\pip install -r requirements-dev.txt` (xong)
- [~] `import_from_sheet.py`: bỏ, không còn cần (SQLite là nguồn chính, mẫu nhập qua giao diện); Sheet cũ không còn đồng bộ
- [x] Màn hình Tra cứu (ưu tiên điện thoại), xong 2026-11-11: `app/search.py` (truy vấn), `app/main.py` (FastAPI), `app/templates/`, `app/static/`. Chạy: `.venv\Scripts\python -m app.main` rồi mở `http://<IP máy>:8000`. Chưa có đăng nhập; ảnh phục vụ qua `/img/<mã ảnh>` có kiểm tra cờ `shareable`, không bao giờ phục vụ ảnh gốc `goc/`
- [x] Màn hình Thêm mới, xong 2026-11-11: `/them` (form), `/them/ma` (xem trước mã), `app/entry.py` (đọc và kiểm tra form, lưu ảnh tạm). Nhập kiểu trồng, các dòng hoa (mã hoa, 1/2 vòi, số cây), loại chậu, giá lẻ/sỉ tùy chọn, ghi chú, nhiều ảnh (chọn từng ảnh một được, chọn ảnh chính, tick "Chỉ nội bộ"). Hiện mã sẽ cấp trước khi lưu. Có lỗi nhập liệu thì không tạo gì. **Chưa có:** chọn chậu cụ thể từ kho chậu
- [x] Sửa mẫu và quản lý ảnh, xong 2026-11-11: trang `/p/<id>/sua` (sửa loại chậu, giá, ghi chú, ẩn/hiện; ảnh: đổi ảnh chính, tick "Chỉ nội bộ", xóa, thêm ảnh mới) và luồng **tạo bản mới** `/them?from=<id>` (điền sẵn từ mẫu cũ, mã mới, tùy chọn ẩn mẫu cũ và chép ảnh sang). Danh sách có ô "Hiện cả mẫu đã ẩn"
- [ ] `import_old_photos.py` + màn hình Gán mã (gom nhóm trùng)
- [x] API cho AI và Gửi loạt (2026-11-12): `app/api.py`, `app/batch.py`, `app/settings.py`, trang `/cau-hinh-api`, `/gui-loat`, `scripts/cai_dat_tailscale.bat`. **Còn việc của chủ:** cài Tailscale ở máy cửa hàng và máy Javis, chạy `cai_dat_tailscale.bat`, tạo khóa cho Javis
- [x] Hoàn thiện phần A (2026-11-12): thanh đầu trang (Tra cứu, Thêm, Danh mục, Hệ thống) và chân trang (trạng thái sao lưu, số mẫu, liên kết) trên mọi màn hình; `/danh-muc` (thêm, đổi tên, ẩn kiểu trồng và loại chậu, mã không đổi, không xóa); cảnh báo ảnh trùng khi chọn ảnh (`/anh/kiem-tra`, dHash + sha256); chọn góc chèn mã cho từng ảnh và chèn lại mã từ file gốc (`photo.stamp_position`, migration 0004); `/he-thong` và `/huong-dan`; khôi phục CSDL (`python -m app.db restore`, `scripts/khoi_phuc.bat`); installer tự kiểm tra cổng sau khi cài; 76 test qua
- [x] Chạy nền khi bật máy trên Windows (2026-11-11): `scripts/run_server.bat`, `scripts/install_tasks.ps1` (tác vụ server + sao lưu hằng ngày + luật tường lửa, cần chạy bằng PowerShell Admin), `README.md`, `docs/huong-dan-nhan-vien.md`. **Đã cài trên máy cửa hàng 2026-11-11** (chủ dự án chạy `scripts/cai_dat.bat`; kết quả ở `logs/install.log`: tác vụ KhoAnhLan-Server đang chạy, KhoAnhLan-Backup sẵn sàng, luật tường lửa cho card Wi-Fi; đã kiểm tra `http://192.168.104.2:8000` trả 200 và có mẫu `V3-9-LL-01`; bản sao lưu đầu tiên `data/backups/kho-2026-11-11.db`). Cách cài: `scripts/cai_dat.bat` (bấm đúp, bấm Yes ở hộp thoại Windows; đổi cài đặt hệ thống nên AI không tự chạy). Luật tường lửa áp cho card wifi và mạng con (wifi cửa hàng đang là Public, máy có thêm card Radmin VPN nên không mở cho mọi card); script mới chỉ kiểm cú pháp, chưa đăng ký thử
- [x] Sao lưu (2026-11-11): `python -m app.db backup` / `scripts/backup.bat` chép `data/backups/kho-YYYY-MM-DD.db` (giữ 14 bản, một file đơn, có kiểm tra toàn vẹn, an toàn khi server đang chạy). Còn việc của chủ: cài Google Drive for Desktop và thêm 2 thư mục `photos\` và `data\backups\` (không đồng bộ trực tiếp `kho.db`)

## 10. Nhật ký quyết định

| Ngày | Quyết định |
|---|---|
| 2026-11-18 | **Nhập nhanh, thợ làm, màu hoa, bảng nội bộ (làm xong theo `docs/nhap-nhanh.md`, chưa lên server thật).** Migration 0010: `product.maker`, bảng `quick_entry` (chống tạo trùng theo `message_id`), danh mục `maker` và `flower` (màu theo mã hoa; mã hoa mới tự vào danh mục với màu trống). `app/quick.py`: `parse()` đọc một dòng, dùng chung cho ô "Điền nhanh" trên `/them` (`POST /them/doc-nhanh`) và API ghi `POST /api/v1/nhap-nhanh` (quyền `write`, mặc định tắt; `dry_run=1` chỉ xem trước; 201 đã tạo, 200 trùng `message_id`, 422 lỗi). Trang `/bang` mở cho nhân viên, giá sỉ và nút CSV chỉ khi chủ đăng nhập (`/xuat-csv` vẫn khóa, nhận cùng bộ lọc). Câu hỏi mở mục 9 chưa chốt nên đang mặc định: mỗi mã hoa một màu, "bầu" = cây, tin không ảnh vẫn tạo được. Chưa làm: nối Javis, bảng ngày lệch múi giờ chưa thử trên máy thật. 185 test qua |
| 2026-11-04 | Mã dạng kết hợp: `[Kiểu][Size]-[STT]`, thuộc tính để ở cột riêng (phương án 3, tham khảo cách tách mã và đặc tính của Floricode/VBN) |
| 2026-11-04 | Lưu số cây + tổng cành + cơ cấu cành |
| 2026-11-04 | Tên file ảnh = mã + `_số ảnh`; mã hiển thị trên ảnh; chèn thủ công trước, tự động sau |
| 2026-11-04 | Bắt đầu bằng Google Drive + Google Sheets; đã dựng Sheet và thư mục demo |
| 2026-11-06 | Nhu cầu: kho ảnh để đăng 100 page Facebook + 3 nhân viên tra cứu (điện thoại và máy tính) |
| 2026-11-10 | Chủ dự án biết code, được dùng script, API, tự host |
| 2026-11-10 | **Giai đoạn 1 chạy nội bộ trên 1 máy**: kho ảnh (sắp xếp, thêm mới, tìm kiếm, web tra cứu). Đăng bài để sau |
| 2026-11-10 | So sánh R2 và Cloudinary: nghiêng về R2 cho giai đoạn đăng bài; giai đoạn 1 không dùng cloud storage |
| 2026-11-10 | **Nhiều bộ ảnh với quy tắc khác nhau**: thêm bảng `bo_anh`, quy tắc là tham số dữ liệu, mỗi sản phẩm thuộc 1 bộ; làm bộ `lan` trước (mục 4b). Chờ chủ liệt kê các bộ còn lại |
| 2026-11-10 | **Đổi mô hình thuộc tính:** bỏ đặc điểm, cao/rộng, giá vốn, trạng thái; giá lẻ/sỉ không bắt buộc; "màu" thành "mã hoa" (V3, 89195, A33, HPT), thêm bảng `san_pham_hoa` (mã hoa + số vòi 1/2 + số cây) để một chậu có nhiều giống; tổng cây/vòi tự tính. Thêm cột `da_an` để ẩn mẫu cũ mà không dùng lại mã |
| 2026-11-10 | **Mã sản phẩm mới `{hoa}-x{tổng cây}-{kiểu}-{STT 2 số}`** (ví dụ `V3-x3-TC-01`, nhiều hoa `V3+A33-x15-TT-01`, 2 vòi `V3-2v`). STT bắt buộc vì 3 phần đầu không duy nhất; đếm riêng theo `group_key`. Bỏ size. Mã cũ TCDA-xxxx ngừng dùng |
| 2026-11-10 | **Sửa lại cách tính số lượng trong mã:** = tổng vòi × 3 (hệ số cấu hình `qty_multiplier`), không có chữ `x`. Ví dụ `V3-45-TC-01`, `V3-2v-18-TC-01`, `MIX-45-TT-01`. Các dòng ghi `-x3-`/`-x15-` ở trên là bản hiểu sai, đã thay |
| 2026-11-10 | **Chậu có ≥ 2 mã hoa khác nhau dùng `MIX` trong mã**: `MIX-45-TT-01`. Chỉ một mã hoa thì ghi mã đó (`-2v` chỉ khi mọi cây đều 2 vòi). Bỏ vấn đề thứ tự hoa trong mã. Đã chấp nhận các góp ý triển khai trước đó |
| 2026-11-10 | **DB đặt tên tiếng Anh**: `category`, `collection`, `product`, `product_flower`, `group_counter`, `photo`, `pending_photo` (giao diện và tài liệu vẫn tiếng Việt). Đã sửa Google Sheet theo mô hình mới (hoa 1–3, tổng cây/vòi tự tính, mã mới, giá tùy chọn) |
| 2026-11-10 | **Hệ số 3 trong mã là để bảo mật** (không lộ số lượng thật). Lưu ý: mọi số đều chia hết cho 3 nên dễ đoán; hệ số là tham số `qty_multiplier`, đổi được |
| 2026-11-10 | **Kiến trúc DB 4 lớp** (category / collection / product / bảng mở rộng) và **kho chậu** (`pot_model`, `pot_price`, `pot_item`, bảng giá nhiều `price_list`). Đã viết migration `0001_init.sql` + `0002_seed.sql`, `app/db.py` (kết nối, migrate, sinh mã), 11 test `unittest` đều qua; `data/kho.db` đã tạo |
| 2026-11-16 | **Bố cục logo và mã tự do, mặc định "kiểu 5".** Thay cách đặt ở 4 góc và 6 chỗ cố định bằng `app/layout.py`: bố cục lưu ở `setting.layout` (JSON): logo và mã mỗi khối có tâm (x, y là tỉ lệ ảnh, dùng được cho ảnh dọc, vuông, ngang), cỡ (logo: % chiều rộng ảnh; mã: % chiều rộng ảnh), cùng kiểu mã (`text` chữ có đường kẻ vàng, `pill` viên thuốc, `tag` tem viền), màu chữ, nền, viền (mặc định xanh rêu #264c3c và vàng #ceb070 lấy từ logo Lan Hà Thành). Mặc định = kiểu 5: logo trắng góc dưới phải, đường kẻ vàng, mã `V3-LL-9001` bên dưới (chủ chọn từ ảnh mẫu). Trang `/cau-hinh-anh` thành trình chỉnh kéo thả (kéo, kéo núm vàng đổi cỡ, phím mũi tên, bám lề, căn, ảnh mẫu dọc/vuông/ngang, bản thật vẽ ở máy chủ). Lựa chọn riêng từng ảnh giữ nguyên (`photo.logo` none/color/white, `photo.logo_position` 6 chỗ, `photo.stamp_position` 4 góc) và đè lên bố cục; lựa chọn trùng mặc định thì lưu NULL, mặc định lấy từ chỗ gần nhất của bố cục (`layout.defaults`). Bỏ `settings.logo_config`, các khóa `logo_default/logo_position/logo_width_pct/logo_opacity` và `images.stamp/apply_logo`; cột `collection.stamp_position/stamp_font_pct/stamp_margin_pct` không còn dùng (chưa xóa khỏi schema). **Đổi mặc định:** trước là không ghép logo, giờ là ghép logo trắng nếu đã tải file logo (chưa có file thì chỉ có mã). Ảnh studio đã có logo sẵn: bỏ tick "Ghép logo" hoặc chọn "Không logo" từng ảnh. Ảnh đã có chỉ đổi khi bấm "Áp dụng lại cho mọi ảnh". Không đổi schema (migration không đổi). 144 test qua |
| 2026-11-13 | **Watchdog tự bật lại server.** Server đã tắt hai lần mà không ai biết (nguyên nhân thật chưa rõ, log chỉ ghi `^C`; nghi cửa sổ thu nhỏ bị đóng). `/healthz` trả 200 chỉ khi web và CSDL đều chạy; `scripts/watchdog.ps1` chạy mỗi 5 phút (tác vụ `KhoAnhLan-Watchdog`, đăng ký trong `install_tasks.ps1`), chờ 15 giây rồi thử lại, nếu vẫn không trả lời thì `stop_server.ps1` + `Start-ScheduledTask`, ghi `logs/watchdog.log`. Đã thử trên server thật bằng cách chạy tay script (không phải qua tác vụ): khỏe thì không làm gì, tắt server thì 25 giây sau sống lại. **Chủ cần chạy lại `cai_dat.bat` một lần để đăng ký tác vụ.** Giới hạn: chế độ mặc định (chạy khi đăng nhập, cửa sổ thu nhỏ) chỉ bật lại được khi người dùng đang đăng nhập; muốn tự bật cả khi chưa đăng nhập thì dùng `-Hidden` |
| 2026-11-13 | **Logo tùy chọn trên ảnh gửi khách.** Logo lưu ở `photos/_assets/logo.png` (nằm cùng thư mục ảnh nên Drive sao lưu theo), tự cắt phần trống, nền trắng thành trong suốt; mặc định của bộ (kiểu `none`/`color`/`white`, vị trí trong 6 chỗ, cỡ % chiều rộng, độ đậm) nằm ở bảng `setting`; mỗi ảnh ghi đè bằng `photo.logo` và `photo.logo_position` (NULL = theo mặc định). **Mặc định là Không ghép** vì ảnh studio đã có logo sẵn (thử trên ảnh thật thấy hai logo). Logo trắng có bóng mờ cho ảnh nền tối. Mã tự né logo cùng góc. Ảnh gốc không bao giờ sửa; đổi lựa chọn hay mặc định thì vẽ lại từ file gốc (`images.restyle`; tác vụ nền `app/rerender.py` cho "Áp dụng lại cho mọi ảnh"). Thumbnail và dấu vân tay chống trùng lấy từ ảnh chưa ghép logo. Migration 0006 |
| 2026-11-13 | **Sửa lỗi tìm thấy khi thử các trường hợp biên:** (1) lỗi SQLite "objects created in a thread" ngẫu nhiên gây trang hoặc ảnh lỗi 500 (3 lần trong log server thật) → `check_same_thread=False`, mỗi yêu cầu một kết nối dùng tuần tự; (2) số quá lớn (giá, số cây, id trên địa chỉ, page) gây 500 → giới hạn giá 10^12, số cây 100.000, mã hoa tối đa 12 ký tự, và `OverflowError` trả 404/422; (3) bấm Lưu hai lần tạo hai mẫu → nút tự khóa sau khi gửi form; (4) trang web lạ có thể gửi lệnh vào kho (CSRF) → POST có Origin hoặc Referer khác địa chỉ này bị 403; (5) tìm không dấu không ra → `fold()` bỏ dấu và chữ hoa cho tìm kiếm; (6) thời gian API ghi rõ UTC (`...Z`), trang khóa API hiện giờ địa phương; (7) lỗi giữa chừng khi lưu ảnh (đầy ổ đĩa) để lại file mồ côi → `process_photo` dọn file nếu thất bại. 137 test qua |
| 2026-11-12 | **API cho AI (Javis) và Gửi loạt.** Javis chạy ngoài cửa hàng (mạng Docker 172.18.x) nên không tới được LAN 192.168.104.x; chọn **Tailscale** (mạng riêng) thay vì mở cổng ra internet vì web nhân viên chưa có đăng nhập. API chỉ đọc `/api/v1/...` (ping, products, products/{mã}, photos/{mã ảnh}, catalog, batch, batch.zip), khóa dạng `kho_...` chỉ lưu sha256, hiện một lần; quyền theo từng khóa chỉnh trên trang `/cau-hinh-api` (xem mẫu, giá lẻ, giá sỉ, mẫu ẩn, ảnh, ảnh nội bộ, danh mục, gửi loạt, gắn khóa vào link ảnh); mặc định mọi quyền đọc trừ ảnh nội bộ và gắn khóa vào link. Mẫu mô tả gửi kèm ảnh (`setting.caption_template`) sửa trên trang đó, dùng chung cho nút Chép mô tả, Gửi loạt và API. Gửi loạt cho nhân viên: tick ô trên thẻ (lưu trong trình duyệt), trang `/gui-loat` (chép tất cả mô tả, ZIP, Web Share nhiều ảnh); không tự động gửi qua Zalo cá nhân (vi phạm điều khoản, dễ bị khóa tài khoản). Javis tự gửi qua Zalo bằng API (hướng B). Migration 0005; 100 test qua |
| 2026-11-12 | **Phần A hoàn thiện.** Danh mục sửa được trên giao diện nhưng mã bất biến (mã nằm trong mã sản phẩm và tên file): chỉ thêm, đổi tên, ẩn; luôn còn ít nhất một kiểu trồng đang dùng; giá trị đã ẩn vẫn hiện trên mẫu đang dùng nó. Ảnh trùng được cảnh báo ngay khi chọn (không chặn), so sha256 và dHash (≤ 6 bit). Góc chèn mã lưu theo từng ảnh (NULL = mặc định của bộ), đổi góc thì sinh lại bản có mã từ file gốc. Khôi phục: kiểm tra toàn vẹn bản sao, từ chối nếu cổng server còn mở, giữ file cũ `kho.db.before-restore-<giờ>`. Chân trang cảnh báo đỏ khi lỡ ≥ 2 ngày sao lưu. Nút "+ Thêm" riêng ở trang tra cứu bỏ vì đã có trên thanh đầu trang |
| 2026-11-11 | **Triển khai trên máy cửa hàng (Windows):** server chạy qua tác vụ Task Scheduler, tự chạy lại khi lỗi, ghi `logs/server.log` (xoay vòng ở 5 MB, tắt access log vì mỗi thumbnail là một dòng); cổng và địa chỉ qua `KHO_HOST`/`KHO_PORT`, in địa chỉ LAN khi khởi động; mặc định chạy khi người dùng đăng nhập (cửa sổ thu nhỏ), `-Hidden` để chạy lúc khởi động không cửa sổ. Sao lưu bằng API backup của SQLite (không chép file đang mở) và đồng bộ thư mục backup + ảnh qua Drive for Desktop. Phụ thuộc chuyển sang `requirements.txt`. Khuyến nghị Python từ python.org thay vì Microsoft Store (Store Python hay lỗi khi chạy nền). 50 test qua |
| 2026-11-11 | **Giai đoạn 1 không có đăng nhập:** chạy nội bộ, ai vào được địa chỉ trong wifi cửa hàng đều tra cứu, thêm và sửa được; không phân vai trò. Hệ quả: không có bảng người dùng; giá sỉ chỉ ẩn bằng `collection.price_visibility`; ai cũng xóa (vào `_trash`) và ẩn được mẫu. Làm đăng nhập khi mở ra ngoài wifi cửa hàng (Tailscale) hoặc khi cần phân quyền; khi đó phải khóa `/them` và `/p/<id>/sua` |
| 2026-11-11 | **Sửa mẫu và quản lý ảnh xong.** Không sửa được kiểu trồng, hoa, số cây (nằm trong mã): muốn đổi thì "Tạo bản mới" (mã mới), mẫu cũ ẩn, ảnh được chép từ file gốc và chèn lại mã mới. Đổi ảnh chính = hoán đổi số ảnh với ảnh `_1`, kèm đổi tên 3 file (gốc, có mã, thumbnail) theo hai bước để không đụng tên; xóa ảnh = chuyển vào `photos/_trash/<mã ảnh>/`, không xóa hẳn, số ảnh không dùng lại. Ảnh nội bộ chỉ xem được ở trang sửa qua `/p/<id>/sua/img/...`, không qua `/img/`. 48 test qua. Chưa có đăng nhập (xem quyết định ngay dưới) |
| 2026-11-11 | **Màn hình Thêm mới xong:** lưu sản phẩm và ảnh trong một lần; mọi ảnh được kiểm tra (đuôi file, ≤ 40 MB, giải mã được) trước khi tạo sản phẩm nên không để lại mẫu dở dang; dòng hoa trùng (cùng mã hoa và vòi) được gộp số cây; ảnh "Chỉ nội bộ" đặt `shareable = 0`, `postable = 0`; ảnh chính được chọn sẽ thành `_1`. `db.preview_arrangement_code` xem trước mã mà không tăng bộ đếm. 36 test qua, đã thử đủ luồng trên khung điện thoại |
| 2026-11-11 | **Màn hình Tra cứu xong** (FastAPI + Jinja2, JS thuần ~60 dòng, không cần CDN): tìm theo mã/mã hoa/tên kiểu, lọc kiểu trồng, mã hoa, loại chậu, khoảng giá; lưới thumbnail 2 cột trên điện thoại, 5 cột trên máy tính; trang chi tiết có ảnh, bảng hoa, nút **Chép mô tả** (tên + giá + mã) và **Gửi ảnh** (Web Share trên điện thoại khi có HTTPS; trên máy tính chép ảnh chính để dán vào Zalo; không có HTTPS thì nhắc nhấn giữ ảnh hoặc bấm Tải về). Không hiện giá sỉ trừ khi `collection.price_visibility = 'all'`; mẫu không có ảnh gửi khách hiện khung "Chưa có ảnh gửi khách". 26 test qua, đã xem thử trên khung điện thoại và máy tính |
| 2026-11-11 | **Nhập mẫu đầu tiên vào `data/kho.db`:** `V3-9-LL-01` (lan trắng V3, kiểu **leo lũa** mới, "3 cành", chậu sóng 28x28, loại chậu GS). Đã xác nhận: 3 cây × 1 vòi. Còn giả định: loại chậu GS. Ảnh `_1` có thiệp tên khách nên `shareable = 0`, `postable = 0`. Hai mẫu TCDA cũ vẫn chưa nhập (chờ số liệu). Google Sheet chưa đồng bộ mẫu này |
| 2026-11-11 | **`app/images.py` xong:** chuẩn hóa (xoay EXIF, về sRGB, bỏ alpha), chèn mã theo tham số của bộ ảnh (vị trí, cỡ chữ, lề, cạnh dài, chất lượng, xóa EXIF), thumbnail 400 px, dHash + sha256, `add_photo`. Thư mục ảnh phẳng `goc/ co_ma/ thumb/`. Không tự nhận diện logo: ảnh có logo ở góc chèn mã thì đánh `manual_stamp` hoặc đổi góc |
| 2026-11-10 | **Chốt stack: một repo, Python + FastAPI + Jinja2/HTMX + SQLite + Pillow.** Đã cân nhắc Spring Boot + React (2 repo), TypeScript, PocketBase, Cloudflare: không chọn. Code phân lớp routes → services → repo, ảnh qua lớp `storage` riêng |
| 2026-11-10 | Đề xuất (chờ duyệt): Python + FastAPI + SQLite + Pillow, ảnh trên ổ máy, sao lưu qua Drive for Desktop |

**2026-11-20: đăng nhập, vai trò, giá tham khảo.** Mọi trang cần đăng nhập (bảng `app_user`, cookie ký chứa id và `session_version`); vai trò `staff` và `admin`, các trang chỉ admin nằm ở `auth.ADMIN_PATHS`. Tài khoản có sẵn `admin` / `admin@123456` và `user` / `user@123`. Bỏ giá lẻ, giá sỉ, `price_visibility`; thêm `product.pot_price` (admin nhập), `category.price` (giá một cành của kiểu trồng) và công thức `price_formula` (module `app/pricing.py`, `ast` chỉ cho phép số, `+ - * /`, ngoặc và 4 biến). Giá tham khảo tính lúc hiển thị, thiếu đầu vào thì «—». Giá không ra khỏi nội bộ (mô tả khách, API, CSV). `change_log.username` ghi người sửa. Test: `tests/__init__.py` tự đăng nhập admin cho mọi `TestClient`; test chạy TestClient cần chạy ngoài sandbox (socketpair). Chi tiết: `docs/yeu-cau-dang-nhap-va-gia.md`.

**2026-12-14: bỏ thợ làm.** Chủ không dùng nữa: bỏ ô chọn ở Thêm/Sửa, nhóm lọc, danh mục `maker`, cột CSV, tìm theo tên thợ, trường `maker` của API. Nhập nhanh đưa `anh X` vào ghi chú (trước đây báo lỗi nếu không có thợ đó). Cột `product.maker` và các dòng danh mục cũ vẫn giữ trong CSDL, không có migration xóa.
