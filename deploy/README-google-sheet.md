# Đồng bộ Google Sheet

Apps Script nằm trong sheet kéo dữ liệu đã tính sẵn từ app (`GET /api/sheet-export`, có token). App không giữ
thông tin đăng nhập Google nào, và chủ sheet kiểm soát việc ghi.

## Ghi vào đâu

| Tab | Nội dung | Cột được ghi |
|---|---|---|
| `MMYYYY` (ví dụ `092026`) | Kết quả trong tháng: (1) Paper, Đề tài, NCS từ email KPI, mỗi thành viên được ghi nhận của một công trình một dòng (người gửi lấy theo báo cáo của họ, người còn lại ghi Co-author; công trình báo cáo nhiều lần chỉ ghi một lần cho mỗi người); (2) các việc trong mục **Đã làm** của báo cáo tháng có ngày nằm trong tháng, gán Type tự động (Paper, Đề tài, NCS, Seminar, Giải thưởng, Khác). Việc không có ngày bị bỏ; ngày dạng khoảng (13-14/08) lấy ngày đầu | H:R |
| `MMYYYY-will` | Các dòng "Sẽ làm" của báo cáo tháng, mỗi thành viên một dòng | H:N |
| `ALL` | Các dòng loại Paper, Đề tài, NCS của các tab tháng (không có Seminar, Giải thưởng, Khác), từ `SHEET_SYNC_FROM` | A:J |

Bản ghi chưa gắn được thành viên (email forward không đọc được tên bài) vẫn được ghi, Status giữ "Chưa rõ", Person là người gửi nếu là thành viên lab, nếu không thì để trống.
Công thức đếm ở A:F và công thức tách tác giả ở cột T trở đi không bị đụng tới. Tab tháng chưa có sẽ được nhân bản từ
`Template` / `Template-will`. Chỉ đồng bộ các tháng từ `SHEET_SYNC_FROM` (mặc định `2026-07`) đến tháng hiện tại.

## Cài một lần

1. **Token.** `secrets/sheet_sync_token.txt` đã được tạo; `.env` có `SHEET_SYNC_TOKEN_FILE`. Xem token bằng
   `cat secrets/sheet_sync_token.txt`. Muốn đổi token thì thay nội dung file rồi restart `api`.
2. Build lại image và restart `api`, `worker` để endpoint có hiệu lực.
3. Mở sheet → **Extensions → Apps Script**, dán toàn bộ `deploy/google-sheet-sync.gs`.
4. **Project Settings → Script properties**, thêm hai dòng:
   - `APP_URL` = `https://mmlab.uit.edu.vn/reporter`
   - `SYNC_TOKEN` = nội dung `secrets/sheet_sync_token.txt`
5. Tải lại sheet, thấy menu **MMLab**. Chọn **MMLab → Sync ngay** (lần đầu Google hỏi cấp quyền) và **MMLab → Bật tự động
   (mỗi 5 phút)**. Script chỉ tải dữ liệu đầy đủ khi app báo có thay đổi.
6. (Nút Sync trong app) **Deploy → New deployment → Web app**, Execute as **Me**, Who has access **Anyone**. Chép link
   `…/exec` vào `.env` dòng `SHEET_SYNC_WEBHOOK_URL`, restart `api`. Link này chỉ nhận lệnh khi kèm `SYNC_TOKEN`.

## Lần đồng bộ đầu tiên

Các tab đã có dữ liệu làm tay (ví dụ `092026`, `072026`, `082026`, `ALL`) sẽ được **giữ nguyên và báo lại**, vì script
không biết phần đó là sửa tay hay cũ. Muốn thay một tab bằng dữ liệu của app: mở tab đó rồi chọn
**MMLab → Ghi đè tab đang mở** (chỉ tab đó bị thay). **MMLab → Ghi đè tất cả** thay mọi tab được quản lý. Phiên bản cũ luôn khôi phục
được từ **File → Lịch sử phiên bản**. Sau khi script đã ghi một tab, các lần sau script tự cập nhật; nếu có người sửa
tay tab đó thì script giữ nguyên phần sửa và báo lại cho đến khi chọn Ghi đè tất cả.

Dữ liệu trong app và sheet khác nhau vì sheet là bản chọn lọc làm tay: app có nhiều bản ghi Paper hơn trong `ALL`.
