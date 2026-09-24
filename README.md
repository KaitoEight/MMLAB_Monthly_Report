# MMLab Report

Tổng hợp hoạt động của 12 thành viên MMLab từ Gmail, với dashboard theo tháng,
quý, năm và toàn bộ dữ liệu. Chưa tính điểm KPI.

## Chức năng hiện tại

- Tự đọc Gmail qua IMAP, nhận diện thư forward và trích xuất các loại báo cáo.
- Đối chiếu tên/email với danh sách thành viên chính thức; không giới hạn domain người forward.
- Paper được tự động ghi nhận, bot reply vào thư forward với thông tin đã lấy và
  link chỉnh sửa tùy chọn. Người gửi không phải xác nhận lại và không cần tài khoản.
- Chỉ admin đăng nhập dashboard; có thể sửa/xóa báo cáo, cấp lại link khi cần.
- Báo cáo tháng lấy tháng từ ngày nhận email; Đã/Sẽ là nội dung tự do, thiếu mục nào
  thì lưu null cho mục đó, không áp dụng Rank/Index/Role của Paper.
- Bản thảo luận Word theo 12 thành viên, mỗi người có Đã làm và Sẽ làm, giữ mọi nhóm công việc.
- Bản trường chỉ tổng hợp ngắn gọn bài báo, NCS và đề tài; A.1=A.2, B.1=B.2.
  Số bài theo hạng là các nhóm không cộng trùng; Scopus là nhóm còn lại ngoài các
  hạng đã liệt kê. Số liệu lấy từ dữ liệu thật, không chèn các con số mẫu.
- Tự gửi hai bản Word tới 12 thành viên vào thứ Hai cuối tháng, 09:00 giờ Việt Nam.
- Hỗ trợ triển khai dưới `https://mmlab.uit.edu.vn/reporter/`.

Tự ghi nhận không đồng nghĩa hội nghị đã chấp nhận Paper. Rank/Index vẫn là dữ liệu
khai báo. Một công trình được gộp theo tiêu đề/venue khi thống kê toàn lab, dù có nhiều tác giả.

## Chạy trên Windows

Python 3.12; Node.js đáp ứng Vite 8 (ví dụ Node 22.12 trở lên).

```powershell
git clone https://github.com/KaitoEight/MMLAB_Report_Clean.git
cd MMLAB_Report_Clean
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe setup_local.py
npm ci --prefix frontend
npm run build --prefix frontend
.\.venv\Scripts\python.exe run_local.py
```

Mở `http://localhost:8080`. `setup_local.py` hỏi mật khẩu admin và Gmail App Password
qua nhập ẩn, lưu trong `secrets/`. Mặc định MAIL_MODE=preview chưa gửi email thật.
Đặt MAIL_MODE=smtp trong .env và restart để bật phản hồi/lịch gửi. Email đang chờ
trong preview cũng sẽ được gửi. Link localhost chỉ truy cập được trên máy chạy app.

## Ubuntu và domain /reporter

Xem [hướng dẫn triển khai](deploy/README-reporter.md), cấu hình
[Nginx](deploy/nginx-reporter.conf), [systemd](deploy/mmlab-reporter.service) và
[biến môi trường](deploy/reporter.env.example).

Build giao diện cho đường dẫn này:

```bash
npm ci --prefix frontend
npm run build --prefix frontend -- --base=/reporter/
```

APP_ORIGIN là `https://mmlab.uit.edu.vn`; PUBLIC_BASE_URL là
`https://mmlab.uit.edu.vn/reporter`. Cấu hình mẫu dùng app ở 127.0.0.1:18080 và Nginx
cùng máy. Cần xác định proxy hiện có trước khi áp dụng; không thay DNS hoặc website
MMLab đang chạy. Chưa triển khai hay xác minh trên server 192.168.20.245.

Để giữ dữ liệu Windows: dừng app, chuyển nguyên data/, secrets/ và .env sang Ubuntu;
tạo venv mới. Giữ database để giữ sửa/xóa, link, bản thảo, lịch sử gửi và tránh gửi
trùng. Chỉ chạy một worker cho hộp thư. Cấu hình systemd dùng SQLite như bản Windows.
Docker Compose ở thư mục gốc là lựa chọn PostgreSQL cài mới; không tự chuyển dữ liệu
SQLite. Không dùng migrate_sqlite.py cũ như công cụ chuyển toàn bộ workflow.

## Cập nhật bản đang chạy

Sao lưu data/, secrets/ và .env; dừng app; `git pull --ff-only`; cập nhật Python
requirements và npm dependencies; build frontend đúng đường dẫn, rồi restart.
Nếu đã clone repo mới nhất thì không chạy lại các file update_mmlab_*.py cũ.
Không commit .env, secrets/, data/, cache Gmail hoặc bản sao lưu.

Luồng email: [PAPER_CONFIRMATION.md](PAPER_CONFIRMATION.md).

## Kiểm thử

```bash
python -m pip install -r backend/requirements-dev.txt
cd backend
python -m pytest tests -q
```

Bản cập nhật được kiểm tra với 153 test backend và build frontend cho /reporter/.
Test bao gồm quyền admin, form công khai, CSRF, cookie theo path, gộp công trình,
phân nhóm thành viên, lịch tháng và SMTP giả lập. Chưa kiểm tra gửi Gmail thật hoặc
cấu hình Nginx trên server trường.
