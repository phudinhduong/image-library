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

## 6. Các màn hình

| Địa chỉ | Việc |
|---|---|
| `/` | Tra cứu: tìm, lọc, xem ảnh, chép mô tả |
| `/them` | Thêm mẫu mới (mã sẽ cấp hiện trước khi lưu, cảnh báo ảnh trùng, chọn góc chèn mã cho từng ảnh) |
| `/p/<id>/sua` | Sửa mẫu và ảnh (đổi ảnh chính, góc chèn mã, xóa, thêm) |
| `/danh-muc` | Thêm hoặc ẩn kiểu trồng, loại chậu (mã không đổi và không xóa được) |
| `/gui-loat` | Gửi loạt: các mẫu đã tick ở trang tra cứu, chép tất cả mô tả, tải ZIP, gửi nhiều ảnh |
| `/cau-hinh-anh` | Logo cửa hàng ghép lên ảnh gửi khách: tải logo, mặc định, vị trí, cỡ, độ đậm, vẽ lại ảnh đã có |
| `/cau-hinh-api` | Khóa API cho chương trình ngoài (Javis), chọn quyền đọc, sửa mẫu mô tả gửi kèm ảnh |
| `/he-thong` | Địa chỉ cho nhân viên, bản sao lưu, dung lượng |
| `/huong-dan` | Hướng dẫn nhân viên (nội dung từ `docs/huong-dan-nhan-vien.md`) |

## 7. Logo trên ảnh

Trang `/cau-hinh-anh` (link **Logo** ở chân trang):
1. Tải logo (PNG nền trong suốt là tốt nhất; JPG hoặc WEBP nền trắng thì nền trắng tự thành trong suốt). Phần trống quanh logo tự được cắt.
2. Chọn mặc định cho ảnh mới: **Không ghép** (mặc định), **Logo màu**, hoặc **Logo trắng** (cho ảnh nền tối, có bóng mờ để đọc được). Chọn vị trí (6 chỗ), cỡ (% chiều rộng ảnh) và độ đậm. Ảnh xem trước thay đổi ngay khi chỉnh.
3. Mỗi ảnh còn chọn riêng được ở form **Thêm** và **Sửa** (ô *Logo* và *Vị trí logo*, hiện khi đã có logo).
4. Đổi mặc định thì chỉ ảnh mới theo. Muốn ảnh đã có đổi theo, bấm **Áp dụng lại cho mọi ảnh** (vẽ lại từ file gốc, khoảng 0,5 giây mỗi ảnh, chạy nền).

Lưu ý: ảnh studio đã có logo sẵn thì để **Không ghép**, kẻo bị hai logo. Mã sản phẩm tự né logo: cùng góc thì mã dịch lên trên hoặc xuống dưới logo. Ảnh gốc không bao giờ bị sửa; logo cũ khi thay hoặc xóa được giữ trong `photos\_trash\_assets`.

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

Biến môi trường: `KHO_DB`, `KHO_PHOTOS`, `KHO_HOST`, `KHO_PORT`. Chưa có đăng nhập: ai vào được địa chỉ đều tra cứu, thêm và sửa được, nên **không mở cổng 8000 ra internet**.

Hướng dẫn cho nhân viên: [docs/huong-dan-nhan-vien.md](docs/huong-dan-nhan-vien.md).
