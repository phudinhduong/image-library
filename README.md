# Kho ảnh chậu lan

Web nội bộ để tra cứu, thêm và sửa mẫu chậu hoa lan kèm ảnh. Chạy trên một máy Windows ở cửa hàng; nhân viên mở bằng điện thoại hoặc máy tính cùng wifi. Thiết kế và nhật ký quyết định nằm ở [CONTEXT.md](CONTEXT.md).

## 1. Cài đặt (làm một lần)

Cần Python 3.11 trở lên. **Nên cài bản từ python.org** (tick "Add python.exe to PATH"). Bản Python từ Microsoft Store hay lỗi khi chạy nền.

```bash
cd D:\image-library
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m app.db
```

Lệnh cuối tạo `data\kho.db`. Dữ liệu nằm ở `data\` (cơ sở dữ liệu) và `photos\` (ảnh); cả hai **không** nằm trong git.

## 2. Chạy thử

Bấm đúp `scripts\run_server.bat` (hoặc `.venv\Scripts\python -m app.main`). Dòng đầu của `logs\server.log` (hoặc cửa sổ đang chạy) cho biết địa chỉ, ví dụ `http://192.168.1.20:8000`. Mở địa chỉ đó trên điện thoại cùng wifi.

## 3. Chạy nền, tự bật khi mở máy

**Cách nhanh:** bấm đúp **`scripts\cai_dat.bat`**, Windows hỏi quyền thì bấm **Yes**. Đợi đến khi hiện "Installed".

Hoặc tự chạy: mở **PowerShell bằng quyền Admin** (chuột phải nút Start, chọn Terminal (Admin)):

```bash
cd D:\image-library
powershell -ExecutionPolicy Bypass -File scripts\install_tasks.ps1
```

Script này tạo 4 thứ, đều gỡ được bằng `-Remove`:
- tác vụ **KhoAnhLan-Server**: bật server khi người dùng đăng nhập Windows, tự chạy lại nếu lỗi;
- tác vụ **KhoAnhLan-Backup**: sao lưu CSDL mỗi ngày lúc 23:00;
- tác vụ **KhoAnhLan-Watchdog**: cứ 5 phút kiểm tra `/healthz`; server không trả lời thì tự tắt hẳn và bật lại, ghi một dòng vào `logs\watchdog.log` (khỏe thì không ghi gì). Đã thử: tắt server, 25 giây sau tự sống lại;
- một luật **tường lửa** mở cổng 8000, chỉ trên card mạng của wifi cửa hàng và chỉ cho máy cùng mạng con (không phụ thuộc wifi đang là Public hay Private, các card khác như VPN vẫn đóng).

Tùy chọn: `-Hidden` (không hiện cửa sổ, chạy ngay khi bật máy dù chưa đăng nhập), `-Port 8080`, `-BackupTime 22:30`. **Nên dùng `-Hidden` sau khi đã cài Python từ python.org**; script tự kiểm tra cổng 8000 đã lắng nghe chưa và báo nếu không (khi đó cài lại không kèm `-Hidden`).

Sau khi cài, kiểm tra: mở địa chỉ trong `logs\server.log` trên một điện thoại khác. Nếu không vào được:
1. Điện thoại phải cùng wifi với máy cửa hàng, không dùng wifi khách hay 4G.
2. Một số wifi bật "AP isolation" (cách ly thiết bị) khiến điện thoại không thấy máy tính; tắt tính năng này trong trang quản trị router.
3. `logs\server.log` có báo lỗi không (cổng 8000 đã bị chương trình khác dùng thì đổi `-Port`).

**Địa chỉ cố định:** địa chỉ IP của máy có thể đổi khi khởi động lại router. Vào trang quản trị router, đặt "DHCP reservation" (gán IP cố định) cho máy này, rồi gửi địa chỉ cho nhân viên và bảo họ "Thêm vào màn hình chính".

**Máy có tự đăng nhập không?** Cách mặc định chỉ bật server sau khi ai đó đăng nhập Windows. Nếu máy hay khởi động lại mà không ai đăng nhập, dùng `-Hidden` hoặc cho Windows tự đăng nhập.

## 4. Sao lưu và khôi phục

- Mỗi ngày tác vụ Backup chép CSDL thành `data\backups\kho-YYYY-MM-DD.db` (một file, giữ 14 bản mới nhất). Chạy tay: `scripts\backup.bat`.
- **Ảnh** nằm ở `photos\`. Cài **Google Drive for Desktop**, vào Preferences > Folders from your computer > Add folder, và thêm **`D:\image-library\photos`** và **`D:\image-library\data\backups`**. Đừng đồng bộ trực tiếp `data\kho.db` (file đang mở, dễ hỏng bản sao).
- Mỗi bản sao CSDL luôn đi kèm bộ ảnh `photos\` tại cùng thời điểm; ảnh đã xóa ở trang sửa nằm trong `photos\_trash\`.

**Khôi phục CSDL:** bấm đúp `scripts\khoi_phuc.bat` (khôi phục từ bản sao mới nhất) hoặc chạy `scripts\khoi_phuc.bat data\backups\kho-2026-11-11.db` để chọn bản. Script tắt server, kiểm tra bản sao, thay `data\kho.db` (file cũ được giữ lại tên `kho.db.before-restore-<giờ>`, không mất gì), rồi bật server lại. Nếu bản sao hỏng hoặc server không tắt được thì script dừng và không đổi gì.

**Nếu server tự tắt:** xem `logs\watchdog.log` (mỗi lần tự bật lại có một dòng) và `logs\server.log` (nguyên nhân). Cài đặt trước ngày 13/11 chưa có watchdog: bấm đúp lại `scripts\cai_dat.bat` là có (chạy lại bao nhiêu lần cũng được).

**Kiểm tra định kỳ:** chân trang mọi màn hình hiện dòng sao lưu: xanh nếu bản gần nhất trong 1 ngày, đỏ ("Chưa sao lưu N ngày") nếu đã lỡ. Trang **Hệ thống** liệt kê các bản sao, dung lượng ảnh và ổ đĩa còn trống.

## 5. Cập nhật phiên bản

1. Tắt server bằng `powershell -File scripts\stop_server.ps1`, chép code mới đè lên (không đụng `data\`, `photos\`, `.venv\`).
2. `.venv\Scripts\pip install -r requirements.txt`
3. Bật lại: `Start-ScheduledTask KhoAnhLan-Server`. Cấu trúc CSDL tự nâng cấp khi khởi động; nên chạy `scriptsackup.bat` trước.

### Mật khẩu chủ

**Mọi trang đều cần đăng nhập** ở `/dang-nhap` (nhớ 30 ngày), trừ `/healthz` và `/api/v1` (API dùng khóa API riêng). Có hai vai trò:

- **Nhân viên** (`staff`): tra cứu, gửi ảnh, thêm mẫu, nhập nhanh, sửa mẫu (ghi chú, thợ, chậu, thẻ, ảnh), xem giá tham khảo và giá chậu nhưng không sửa giá.
- **Admin**: làm được tất cả, gồm sửa giá chậu, ẩn mẫu, xóa ảnh, `/danh-muc` (kể cả giá kiểu trồng), `/cong-thuc-gia`, `/tai-khoan`, `/cau-hinh-*`, `/he-thong`, `/thung-rac`, `/gia-hang-loat`, `/xuat-csv`.

**Tài khoản có sẵn** (tạo lúc chạy lần đầu): `admin` / `admin@123456` và `user` / `user@123`. **Hãy đổi mật khẩu** (bấm tên ở góc phải trên, hoặc admin đổi ở `/tai-khoan`) trước khi mở máy ra ngoài mạng nội bộ. Admin thêm tài khoản riêng cho từng nhân viên ở `/tai-khoan` để nhật ký ghi đúng người sửa. Khóa tài khoản hoặc đổi mật khẩu thì người đó bị đăng xuất. Quên mật khẩu admin: bấm đúp `scripts\dat_mat_khau.bat` (hoặc `python -m app.auth reset admin`). Nhập sai mật khẩu 5 lần thì khóa tài khoản 5 phút.

**Giá tham khảo:** `/cong-thuc-gia` (admin) chứa một công thức, mặc định `gia_chau + gia_kieu * so_canh`. `gia_chau` là giá chậu nhập tay từng mẫu, `gia_kieu` là giá một cành của kiểu trồng (nhập ở `/danh-muc`), `so_canh` = tổng số vòi, `so_cay` = tổng số cây. Giá tính lúc hiển thị, không làm tròn, thiếu số nào thì hiện «—». Không có giá lẻ, giá sỉ hay tổng giá bán. **Giá chỉ dùng trong nội bộ**: không vào mô tả gửi khách, API hay CSV. Mọi thay đổi trên mẫu được ghi lại (kèm tên người sửa) và hiện ở cuối trang sửa.

## 6. Các màn hình

| Địa chỉ | Việc |
|---|---|
| `/` | Tra cứu: tìm, lọc, xem ảnh, chép mô tả |
| `/them` | Thêm mẫu mới, nhập bằng một dòng như `242 mini 4 bầu - tc - anh khanh` hoặc điền từng ô (mã sẽ cấp hiện trước khi lưu, cảnh báo ảnh trùng, chọn góc chèn mã cho từng ảnh) |
| `/bang` | Bảng nội bộ: cả kho dạng bảng, tìm, lọc, sắp xếp, chọn cột; chủ xuất CSV theo bộ lọc |
| `/p/<id>/sua` | Sửa mẫu và ảnh (đổi ảnh chính, góc chèn mã, xóa, thêm) |
| `/danh-muc` | Thêm hoặc ẩn kiểu trồng, loại chậu, thợ làm; điền màu cho mã hoa (mã không đổi và không xóa được) |
| `/gui-loat` | Gửi loạt: các mẫu đã tick ở trang tra cứu, chép tất cả mô tả, tải ZIP, gửi nhiều ảnh |
| `/cau-hinh-anh` | Logo và mã trên ảnh gửi khách: tải logo, kéo thả đặt chỗ và đổi cỡ, kiểu mã, màu, vẽ lại ảnh đã có |
| `/cau-hinh-api` | Khóa API cho chương trình ngoài (Javis), chọn quyền đọc, sửa mẫu mô tả gửi kèm ảnh |
| `/he-thong` | Địa chỉ cho nhân viên, bản sao lưu, dung lượng |
| `/huong-dan` | Hướng dẫn nhân viên (nội dung từ `docs/huong-dan-nhan-vien.md`) |

## 7. Logo và mã trên ảnh

Trang `/cau-hinh-anh` (link **Logo** ở chân trang). Mặc định là **kiểu 5**: logo trắng ở góc dưới phải, một đường kẻ vàng, mã ngay bên dưới.
1. Tải logo (PNG nền trong suốt là tốt nhất; JPG hoặc WEBP nền trắng thì nền trắng tự thành trong suốt). Phần trống quanh logo tự được cắt. Chưa có logo thì ảnh chỉ có mã.
2. **Kéo** logo hoặc mã trên ảnh mẫu để đặt chỗ, **kéo núm vàng** ở góc dưới phải để to hay nhỏ. Bấm vào khối rồi dùng phím mũi tên để nhích từng chút (Shift: nhích xa; `+` `-`: đổi cỡ). Khối tự bám lề, đường giữa và thẳng hàng với khối kia (giữ Alt để tắt). Có nút căn giữa, căn mã thẳng hàng với logo, ảnh mẫu dọc, vuông hoặc ngang. Ảnh **Bản thật** bên dưới vẽ đúng như ảnh gửi khách.
3. Kiểu mã: *Chữ có đường kẻ vàng* (mặc định), *Viên thuốc* hoặc *Tem viền*; chỉnh cỡ chữ, màu chữ, màu nền, màu viền (mặc định là xanh rêu và vàng đồng của logo). Logo: trắng hoặc màu gốc, cỡ, độ đậm. **Về kiểu 5 mặc định** để quay lại.
4. Bấm **Lưu bố cục**. Vị trí lưu theo tỉ lệ nên dùng được cho ảnh dọc, vuông, ngang. Chỉ ảnh thêm sau đó theo bố cục mới; muốn ảnh đã có đổi theo, bấm **Áp dụng lại cho mọi ảnh** (vẽ lại từ file gốc, khoảng 0,5 giây mỗi ảnh, chạy nền).
5. Mỗi ảnh còn chọn riêng được ở form **Thêm** và **Sửa**: ô *Logo* (không logo, màu, trắng), *Vị trí logo* (6 chỗ) và *Vị trí mã* (4 góc). Không chọn thì ảnh theo bố cục chung.

Lưu ý: ảnh studio đã có logo sẵn thì bỏ tick **Ghép logo** (hoặc chọn *Không logo* cho từng ảnh), kẻo bị hai logo. Hai khối chồng lên nhau thì mã dịch lên trên hoặc xuống dưới logo. Ảnh gốc không bao giờ bị sửa; logo cũ khi thay hoặc xóa được giữ trong `photos\_trash\_assets`. Bố cục lưu ở bảng `setting` (khóa `layout`, JSON), mã xem `app/layout.py`.

## 8. API cho AI (Javis) ở ngoài cửa hàng

1. Vào **API** (chân trang) hoặc `/cau-hinh-api`, tạo khóa "Javis", chọn quyền. Chép khóa ngay (chỉ hiện một lần).
2. Cài **Tailscale** trên máy cửa hàng và trên máy chạy Javis (cùng tài khoản).
3. Trên máy cửa hàng, bấm đúp `scripts\cai_dat_tailscale.bat` (bấm Yes). Script mở cổng 8000 chỉ cho thiết bị Tailscale và in địa chỉ dạng `http://100.x.y.z:8000`.
4. Javis gọi `http://100.x.y.z:8000/api/v1/...` với header `Authorization: Bearer <khóa>`. Danh sách đường dẫn có trên trang API.

Đổi quyền, tắt hay đổi khóa đều làm trên trang API, không cần sửa code. Gỡ cổng Tailscale: `powershell -File scripts\allow_tailscale.ps1 -Remove` (quyền Admin).

## 9. Dành cho người phát triển

```bash
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m unittest
```

Biến môi trường: `KHO_DB`, `KHO_PHOTOS`, `KHO_HOST`, `KHO_PORT`. Đã có đăng nhập, nhưng vẫn nên **không mở cổng 8000 ra internet** (mật khẩu mặc định phải đổi trước).

Hướng dẫn cho nhân viên: [docs/huong-dan-nhan-vien.md](docs/huong-dan-nhan-vien.md).

### Thêm ở Đợt 3

| Địa chỉ | Việc |
|---|---|
| `/` | Sắp xếp (mới nhất, giá chậu tăng, giá chậu giảm), lọc theo thẻ, số cây, số vòi. Ô tìm khớp cả ghi chú và loại chậu |
| `/p/{id}/sua` | Gắn thẻ theo dịp (Tết, Khai trương, Sinh nhật, Chia buồn, hoặc thẻ mới) |
| `/gia-hang-loat` | (admin) Tick mẫu, Gửi loạt, "Sửa giá chậu các mẫu này": đặt giá mới hoặc tăng giảm %, xem trước rồi áp dụng |
| `/cong-thuc-gia` | (admin) Công thức giá tham khảo, xem thử trên mẫu thật |
| `/tai-khoan` | (admin) Thêm, khóa, đổi vai trò, đặt lại mật khẩu |
| `/thung-rac` | (chủ) Khôi phục ảnh đã xóa, xóa hẳn ảnh quá 30 ngày |
| `/xuat-csv` | (chủ) Tải danh sách mẫu, mở bằng Excel |
