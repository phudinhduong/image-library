    # Tailscale: cho Javis đọc kho ảnh từ xa

## Tailscale là gì?

Một "đường hầm riêng" nối các máy của bạn với nhau qua internet, như thể cùng một wifi. Chỉ máy nào bạn đăng nhập vào **tài khoản Tailscale của bạn** mới vào được. Người ngoài không thấy gì.

- Miễn phí (đến 100 thiết bị).
- Không cần chỉnh router, không mở cổng ra internet.

Ở đây cần nối **2 máy**: máy cửa hàng (chạy kho ảnh) và máy chạy Javis.

---

## Bước 1. Tạo tài khoản (làm 1 lần)

1. Vào **tailscale.com**, bấm **Get started**.
2. Đăng nhập bằng Google hoặc Microsoft. Dùng **một** tài khoản cho mọi máy.

## Bước 2. Cài trên máy cửa hàng

1. Vào **tailscale.com/download**, tải bản **Windows**, cài như phần mềm bình thường.
2. Biểu tượng Tailscale hiện ở góc dưới bên phải màn hình (cạnh đồng hồ). Bấm vào, chọn **Log in**, đăng nhập đúng tài khoản ở bước 1.
3. Mở thư mục `D:\image-library\scripts`, **bấm đúp `cai_dat_tailscale.bat`**, Windows hỏi thì bấm **Yes**.
4. Cửa sổ hiện dòng **`Javis can use: http://100.x.y.z:8000`**. **Ghi lại địa chỉ này.**

## Bước 3. Tắt "hết hạn đăng nhập" cho máy cửa hàng (quan trọng)

Mặc định Tailscale bắt đăng nhập lại sau khoảng 6 tháng. Máy cửa hàng chạy cả ngày nên tắt việc này:

1. Vào **login.tailscale.com/admin/machines**.
2. Ở dòng máy cửa hàng, bấm dấu **…**, chọn **Disable key expiry**.

## Bước 4. Cài trên máy chạy Javis

Người quản lý máy Javis làm bước này:

- Máy Windows hoặc Mac: tải ở **tailscale.com/download**, đăng nhập **cùng tài khoản**.
- Máy Linux hoặc máy chủ Docker: chạy 2 lệnh

  ```bash
  curl -fsSL https://tailscale.com/install.sh | sh
  sudo tailscale up
  ```

  rồi mở đường link hiện ra để đăng nhập cùng tài khoản.

Javis chạy trong Docker thì cài Tailscale trên **máy chủ** chứa Docker, không cần cài vào trong container.

## Bước 5. Tạo khóa cho Javis

1. Trên máy cửa hàng, mở kho ảnh, bấm **API** ở cuối trang.
2. Ở "Tạo khóa mới", gõ tên **Javis**, bấm **Tạo khóa**.
3. Bấm **Chép khóa**. Khóa chỉ hiện một lần.

## Bước 6. Đưa cho Javis 2 thứ

- **Địa chỉ:** `http://100.x.y.z:8000` (ghi ở bước 2)
- **Khóa:** `kho_...` (chép ở bước 5)

Javis kiểm tra kết nối bằng:

```bash
curl -H "Authorization: Bearer KHOA_CUA_BAN" http://100.x.y.z:8000/api/v1/ping
```

Thấy `"ok": true` là xong.

---

## Khi có trục trặc

| Hiện tượng | Kiểm tra |
|---|---|
| Javis báo hết thời gian chờ | Biểu tượng Tailscale ở máy cửa hàng có đang **Connected** không. Máy cửa hàng có đang bật và server có chạy không (mở thử `http://localhost:8000`) |
| Báo `401` | Khóa sai, đã bị tắt hoặc đã đổi. Vào trang API kiểm tra, cần thì bấm **Đổi khóa** |
| Báo `403` | Khóa thiếu quyền. Vào trang API, tick thêm quyền cho khóa Javis, bấm **Lưu khóa này** |
| Cửa sổ `cai_dat_tailscale.bat` báo chưa cài Tailscale | Làm lại bước 2 (cài và đăng nhập) rồi chạy lại |

## Thêm: điện thoại nhân viên dùng từ xa

Cài app **Tailscale** trên điện thoại, đăng nhập cùng tài khoản. Khi không ở cửa hàng vẫn mở được kho ảnh bằng `http://100.x.y.z:8000`.

Lưu ý: ai đăng nhập tài khoản Tailscale này đều vào được **toàn bộ** kho ảnh (kể cả sửa, xóa), vì trang nhân viên chưa có đăng nhập. Chỉ đưa tài khoản cho người tin cậy.

## Gỡ bỏ

- Đóng cổng cho Tailscale: chạy `powershell -File scripts\allow_tailscale.ps1 -Remove` bằng quyền Admin.
- Ngừng hẳn: gỡ Tailscale trong Settings > Apps như phần mềm bình thường.

## HTTPS cho nút "Gửi ảnh" trên điện thoại (tùy chọn)

Nút **Gửi ảnh** dùng Web Share, chỉ chạy trên HTTPS. Trên máy cửa hàng, chạy một lần:

```
tailscale serve --bg 8000
```

Tailscale in ra địa chỉ dạng `https://tenmay.tailnet.ts.net`. Điện thoại nhân viên cần cài Tailscale và đăng nhập cùng tài khoản.

**Lưu ý:** qua `tailscale serve`, yêu cầu đến từ chính máy cửa hàng nên luật "Tailscale chỉ gọi API" không áp dụng. Vì vậy **đổi mật khẩu mặc định của `admin` và `user` trước** (bấm tên ở góc phải trên, hoặc `/tai-khoan`). Mọi trang đều cần đăng nhập, trang cấu hình và danh mục chỉ admin vào được. Tắt: `tailscale serve reset`.
