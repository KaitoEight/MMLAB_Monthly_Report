# Luồng Paper: tự ghi nhận và reply kết quả

1. Worker đọc Gmail qua IMAP theo chu kỳ (mặc định 60 giây sau mỗi lượt).
2. Thư forward được nhận diện là Paper được trích xuất thông tin và mapping thành viên.
3. Báo cáo tự được ghi nhận/approved dù có trường chưa đầy đủ. Thiếu/sai vẫn được
   lưu để người gửi hoặc admin sửa; không gán điểm cho người ngoài danh sách lab.
4. Email phản hồi có tiêu đề Re: theo thư forward, In-Reply-To là Message-ID bên ngoài
   và giữ chuỗi References. Không dùng ID hay địa chỉ hội nghị trong nội dung trích dẫn.
5. Email hiển thị thông tin đã lưu, các trường cần bổ sung và link sửa tùy chọn.
   Người gửi không phải vào xác nhận nếu thông tin đã đúng.
6. Link không yêu cầu đăng nhập; token chỉ cho phép sửa đúng Paper, hết hạn sau 7 ngày.
   Có thể sửa nhiều lần trong hạn; kiểm tra revision ngăn ghi đè bản mới của người khác.
7. Admin có thể sửa/xóa, xác nhận nội bộ hoặc cấp lại link. Xóa thu hồi link và hủy
   email đang chờ; quét lại Gmail không tự khôi phục báo cáo đã xóa.

## Cấu hình

Demo Windows: MAIL_MODE=preview, PUBLIC_BASE_URL=http://localhost:8080.
Domain thật:

```dotenv
MAIL_MODE=smtp
APP_ORIGIN=https://mmlab.uit.edu.vn
PUBLIC_BASE_URL=https://mmlab.uit.edu.vn/reporter
COOKIE_SECURE=true
SESSION_COOKIE_PATH=/reporter
```

Gmail App Password được nhập qua setup_local.py, không đặt vào mã nguồn. APP_ORIGIN
không có path. Frontend cần build với --base=/reporter/ và proxy theo deploy/.
Email pending/retry sẽ dùng link domain mới khi restart. Thư đã gửi không bị gửi lại;
link localhost trong email cũ không thể tự đổi, admin cần cấp link mới nếu muốn.

## Mail trùng tên

Mail mới trùng tên với báo cáo đã có không tạo biên nhận. Mail được để riêng, chưa tính, và người gửi nhận mail hỏi
(`backend/duplicates.py`, trang `#duplicate=`, tab admin Mail trùng). Chọn giữ hoặc thay thì mới có biên nhận như thường.

## Định tuyến và chống gửi trùng

- Chỉ gửi tới outer From của người forward, không reply-all và không dùng Reply-To khác.
- Chặn thư tự động, danh sách, no-reply và chính hộp thư lab.
- Thư lịch sử trước mốc AUTO_REPLY_SINCE không tự được phản hồi hàng loạt.
- Nhập JSON không được coi là thư mới từ worker và không tự phát email.
- SMTP chấp nhận gửi không có nghĩa người nhận đã đọc thư.
- Kết quả gửi không rõ do mất kết nối được giữ unknown, không tự gửi lại.
- Nếu outer Message-ID thiếu/sai thì không thể đảm bảo Gmail ghép đúng hội thoại;
  không lấy ID trong phần trích dẫn để thay thế. Threading đã test bằng SMTP giả lập.

Approval tiếp nhận, hợp lệ dữ liệu và trạng thái công bố Accepted là ba thông tin
riêng. Approval không xác minh bài đã xuất bản hoặc thực sự được Scopus/ISI lập chỉ mục.
