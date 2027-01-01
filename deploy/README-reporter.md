> **Đã cũ.** App hiện chạy bằng Docker trên 192.168.28.17, địa chỉ https://mmlab.uit.edu.vn/reporter: xem README.md, mục "Cài trên Docker hiện tại".

# MMLab Reporter trên Ubuntu — /reporter

URL: https://mmlab.uit.edu.vn/reporter/.
Máy đích: 192.168.20.245. Chưa xác định cổng 1122 là SSH hay cổng web.
Đây là cấu hình chuẩn bị để triển khai, chưa được chạy trên server thật.

## 1. Mô hình

Giữ database SQLite, secrets và IMAP cache từ Windows; không chuyển sang PostgreSQL
trong lần triển khai này. Một dịch vụ systemd chạy API và một Gmail worker.
Nginx HTTPS đang phục vụ domain chuyển riêng /reporter/ tới 127.0.0.1:18080/.
Các bước Nginx dưới đây giả định Nginx và app cùng máy. Nếu domain do máy khác
hoặc Apache/IIS quản lý, cần cấu hình reverse proxy ở chính máy đang phục vụ domain;
không đổi DNS của toàn bộ mmlab.uit.edu.vn chỉ để thêm đường dẫn này.
Địa chỉ LAN 192.168.20.245 chỉ truy cập được qua mạng trường/VPN phù hợp.

## 2. Chuẩn bị trên Windows

Nếu clone/pull repo hiện tại thì đã có toàn bộ cập nhật, không chạy patch cũ. Dừng app Windows, sau đó chạy:

```powershell
npm ci --prefix frontend
npm run build --prefix frontend -- --base=/reporter/
```

Sao lưu và chuyển nguyên data/, secrets/, .env của app đã dừng. Giữ cả file SQLite
WAL/SHM nếu còn; không chỉ export JSON vì JSON không giữ đủ lịch sử gửi, xóa, sửa,
link và bản thảo. Chỉ chạy một worker Windows hoặc Ubuntu, không chạy cả hai.

Dùng SFTP/WinSCP qua cổng SSH thực tế để upload dự án vào /opt/mmlab-reporter.
Nếu 1122 là SSH: kết nối `ssh -p 1122 TEN_USER@192.168.20.245`.
Không upload .venv, node_modules, .git, _backups, backups; tạo venv mới trên Ubuntu.
Phải có backend/, frontend/dist/, data/, secrets/, .env và run_local.py.
Upload thêm deploy/ để cài cấu hình. Không đặt secrets trong thư mục web của Nginx.

## 3. Python và quyền chạy (Ubuntu 24.04 / Python 3.12)

```bash
sudo apt update
sudo apt install python3-venv python3-pip
getent passwd mmlab || sudo useradd --system --user-group --home-dir /opt/mmlab-reporter --shell /usr/sbin/nologin mmlab
sudo mkdir -p /opt/mmlab-reporter/data
sudo chown -R mmlab:mmlab /opt/mmlab-reporter
sudo chmod 700 /opt/mmlab-reporter/secrets
sudo chmod 600 /opt/mmlab-reporter/secrets/*.txt /opt/mmlab-reporter/.env
sudo -u mmlab python3 -m venv /opt/mmlab-reporter/.venv
sudo -u mmlab /opt/mmlab-reporter/.venv/bin/pip install -r /opt/mmlab-reporter/backend/requirements.txt
```

Giữ secret/session key đang dùng. Chỉ chạy setup_local.py nếu đây là cài mới và
chưa có secrets. Không đưa App Password vào lệnh hay file cấu hình Nginx.
Frontend đã build trên Windows nên server không cần Node.js.

## 4. Cấu hình .env

Sửa các giá trị tương ứng theo deploy/reporter.env.example. APP_ORIGIN là domain
không có /reporter; PUBLIC_BASE_URL có /reporter. Giữ AUTO_REPLY_SINCE hiện có.
APP_PORT=18080 là cổng nội bộ của app, không phải cổng SSH 1122.

Nếu dữ liệu chuyển từ Windows còn email pending/retry, chúng có thể gửi khi
MAIL_MODE=smtp. Có thể kiểm tra lần đầu với MAIL_MODE=preview, sau đó đổi smtp
và restart dịch vụ. Lịch sử sent được giữ nguyên khi chuyển nguyên database.
Link localhost đã gửi trước đây không tự đổi được trong hộp thư người nhận;
admin có thể cấp link mới cho riêng báo cáo cần thiết sau khi đổi domain.

## 5. Dịch vụ tự chạy

```bash
sudo cp /opt/mmlab-reporter/deploy/mmlab-reporter.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mmlab-reporter
sudo systemctl status mmlab-reporter --no-pager
curl --fail http://127.0.0.1:18080/api/health
```

Kết quả health mong đợi: {"ok":true}. Ở cổng nội bộ API là /api, vì Nginx đã bỏ
prefix. Không thêm --root-path vào uvicorn với cấu hình này.

## 6. Gắn vào website đang có

Chỉ khi Nginx HTTPS của domain chạy cùng máy:

```bash
sudo mkdir -p /etc/nginx/snippets
sudo cp /opt/mmlab-reporter/deploy/nginx-reporter.conf /etc/nginx/snippets/mmlab-reporter.conf
```

Trong server {} HTTPS hiện có với server_name mmlab.uit.edu.vn, thêm:

```nginx
include /etc/nginx/snippets/mmlab-reporter.conf;
```

Giữ nguyên SSL, location / và cấu hình website hiện có. Kiểm tra rồi reload:

```bash
sudo nginx -t
sudo systemctl reload nginx
curl --fail https://mmlab.uit.edu.vn/reporter/api/health
```

Không tạo thêm server_name trùng hoặc thay toàn bộ cấu hình website. Nếu nginx -t
báo lỗi, sửa lỗi trước khi reload. Nếu reverse proxy ở máy khác, địa chỉ loopback
18080 không thể dùng từ máy đó; cần thiết kế kết nối nội bộ đúng và giới hạn nguồn
truy cập trước khi mở cổng. Không mở database/secret/static project root ra Internet.

## 7. Kiểm tra sau triển khai

- /reporter chuyển về /reporter/, dashboard tải được JS/CSS.
- Admin đăng nhập, xem/sửa/xóa và tải Word dưới /reporter/api/... hoạt động.
- Link email có dạng https://mmlab.uit.edu.vn/reporter/#confirm=... và không yêu cầu đăng nhập.
- Forward một Paper thử từ địa chỉ người dùng để kiểm tra reply và mở link.
- Dịch vụ tự chạy sau reboot; app dùng múi giờ VN cho lịch thứ Hai cuối tháng.
- Báo cáo chi tiết theo 12 thành viên; bản trường A1=A2, B1=B2 có thống kê hạng.

Xem log: `sudo journalctl -u mmlab-reporter -n 100 --no-pager`.
Restart sau sửa .env: `sudo systemctl restart mmlab-reporter`.
Sao lưu nhất quán: dừng dịch vụ, sao lưu data/, secrets/, .env, rồi khởi động lại.
Không chạy migrate_sqlite.py cũ vì script đó không chuyển đầy đủ workflow.

Muốn chạy lại demo Windows tại /: build lại bằng `npm run build --prefix frontend`,
APP_ORIGIN/PUBLIC_BASE_URL=http://localhost:8080, APP_PORT=8080,
COOKIE_SECURE=false, SESSION_COOKIE_PATH=/; rồi chạy run_local.py.

Tài liệu tham chiếu:
- https://vite.dev/guide/build#public-base-path
- https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass
