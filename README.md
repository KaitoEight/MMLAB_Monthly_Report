# MMLab Report

Tổng hợp hoạt động của 12 thành viên MMLab từ Gmail, với dashboard theo tháng,
quý, năm và toàn bộ dữ liệu. Chưa tính điểm KPI.

## Chức năng hiện tại

- Tự đọc Gmail qua IMAP, nhận diện thư forward và trích xuất các loại báo cáo.
- Đối chiếu tên/email với danh sách thành viên chính thức; không giới hạn domain người forward.
- Paper được tự động ghi nhận, bot reply vào thư forward với thông tin đã lấy và
  link chỉnh sửa tùy chọn. Người gửi không phải xác nhận lại và không cần tài khoản.
- Thành viên đăng nhập bằng Google: chỉ email trong danh sách 12 thành viên (email @uit.edu.vn,
  cộng Gmail bổ sung qua `MEMBER_GOOGLE_EMAILS_JSON`) được vào. Bật bằng `GOOGLE_CLIENT_ID`
  (OAuth Web client; Authorized JavaScript origins là `APP_ORIGIN`). Khi bật, mật khẩu chung
  của thành viên bị tắt; admin vẫn dùng mật khẩu. Không đặt `GOOGLE_CLIENT_ID` thì giữ cách cũ.
- Tab **Nghiên cứu sinh** (cuối menu, dưới Nộp báo cáo): mỗi thành viên, kể cả thầy Tiệp, có một hàng gồm ngày bắt đầu NCS và dãy bước (mặc định
  10 bước: Học phần bổ sung, Chuyên đề 1, 2, 3, Tiểu luận tổng quan, Seminar 1, 2, Bảo vệ đơn vị chuyên môn, Phản biện kín, Bảo vệ cấp trường). Mỗi
  bước có ba trạng thái: hoàn thành (xanh đậm), đang thực hiện (xanh lá), chưa hoàn thành. Mỗi NCS có dãy bước riêng, sửa ngay trên dãy như vẽ sơ đồ:
  kéo ô để đổi chỗ (hoặc Alt + ←/→), nút × hoặc phím Delete để xóa bước không có, nút + trên đường nối để chèn bước mặc định hoặc bước tự đặt tên,
  nhấp đúp để đổi tên bước tự thêm; mỗi thay đổi lưu ngay và có nút Hoàn tác, có nút khôi phục 10 bước mặc định. Dưới mỗi hàng là dòng bài báo theo
  hạng (chỉ các hạng có bài), đếm mỗi bài một lần theo tên như trang KPI, mọi trạng thái. Email báo cáo là chữ tự do nên tiến độ do **mỗi NCS tự
  cập nhật hàng của mình**; admin và root sửa được của mọi người (ghi người sửa; hai người sửa cùng lúc thì người lưu sau được báo tải lại). Ai cũng
  thấy mọi hàng; hàng của người đang xem nằm đầu, tô màu nổi bật, các hàng khác xếp theo ngày bắt đầu (sớm nhất trước, chưa có ngày ở cuối).
  `NCS_EXCLUDED` (tên đăng nhập) để bỏ ai khỏi tab.
- Ba quyền. **Root**: tài khoản mật khẩu chung (`ADMIN_USER`, đặt là `mmlab`), có mọi quyền của admin
  và thấy thêm các công cụ debug (nhập file JSON, thống kê nộp trường, đối chiếu KPI). **Admin**: các thành viên
  trong `ADMIN_MEMBERS` (mặc định `tiepnv`): sửa/xóa báo cáo, cấp link, sửa báo cáo tháng, gửi email nhắc thành viên
  và điền form nộp trường. **Thành viên**: xem kết quả chung và sửa báo cáo của chính mình.
  Trang Thành viên có nút **Quản lý thành viên**: admin và root đặt thành viên tạm vắng (từ tháng nào, đến tháng nào hoặc
  chưa rõ) và đổi quyền admin của người khác (từ 31/12/2026; trước đó chỉ root). Những thay đổi này lưu trong database; sau lần sửa đầu tiên,
  `ADMIN_MEMBERS` và `MEMBER_PAUSES_JSON` chỉ còn là giá trị khởi đầu.
  Admin và root còn **thêm được thành viên tính KPI** (họ tên, email UIT, các tên dùng trong bài báo): từ lượt đọc thư tiếp theo, bài báo có tên người đó
  được tính cho họ, họ đăng nhập được, nhận email nhắc và có hàng ở tab Nghiên cứu sinh. Thành viên thêm nhầm và chưa có báo cáo nào thì xóa
  được, trừ chính mình; người đã có báo cáo thì dùng Tạm vắng. Thư cũ đã đọc trước khi thêm không được đọc lại.
- Báo cáo tháng lấy tháng từ ngày nhận email; Đã/Sẽ là nội dung tự do, thiếu mục nào
  thì lưu null cho mục đó, không áp dụng Rank/Index/Role của Paper.
- Báo cáo chi tiết Word theo 12 thành viên, mỗi người có Đã làm và Sẽ làm, giữ mọi nhóm công việc.
- Bản trường chỉ tổng hợp ngắn gọn bài báo, NCS và đề tài; A.1=A.2, B.1=B.2.
  Số bài theo hạng là các nhóm không cộng trùng; Scopus là nhóm còn lại ngoài các
  hạng đã liệt kê. Số liệu lấy từ dữ liệu thật, không chèn các con số mẫu.
- Tự gửi email nhắc báo cáo vào thứ Sáu trước thứ Hai cuối tháng, 09:00, rồi gửi hai bản Word vào thứ Hai cuối tháng, 09:00 giờ Việt Nam; cả hai chung một thread, thành viên trả lời ngay trong thread đó.
- Hỗ trợ triển khai dưới `https://mmlab.uit.edu.vn/reporter/`.

Mail không ghi trạng thái được để mặc định Accepted (xem mục 07/11/2026). Rank/Index vẫn là dữ liệu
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


## Cập nhật 28/12/2026: lọc từ tháng/năm đến tháng/năm

Quản lý KPI và Thành viên dùng chung một khoảng thời gian: **Từ** tháng/năm **đến** tháng/năm, tính cả hai đầu, theo ngày nhận.
Thay cho các nút Tháng / Quý / Năm / Tất cả. Mặc định là toàn bộ thời gian; chọn "Từ" sau "đến" thì đầu kia tự dời theo. Bảng,
thống kê, số công trình của từng thành viên và file xuất đều theo khoảng này. Biểu đồ chia theo ngày khi chọn đúng một tháng, theo
tháng đến 24 tháng, dài hơn thì theo năm (`trend` trong `frontend/src/lib/research.ts`).

## Cập nhật 09/11/2026: tab Quản lý dữ liệu nhập

Hai tab "Mail trùng" và "Mail đã xóa" gộp thành một tab "Quản lý dữ liệu nhập" (`/reporter/data`, chỉ admin). Đầu trang có hai nút
chuyển: "Mail trùng" (kèm số mail đang chờ) và "Mail đã xóa"; nội dung từng phần giữ như cũ. Số mail trùng đang chờ hiện trên tab ở
menu. Link cũ `/reporter/duplicates` và `/reporter/deleted` vẫn mở đúng phần tương ứng.

## Cập nhật 09/11/2026: báo cáo tháng đã nộp hay chưa

Ô trạng thái cạnh nút Lưu ở trang Báo cáo tháng không còn ghi "Đã lưu" cho mọi tháng. Giờ ô này ghi "Đã mở form nộp trường ngày
08/11/2026" nếu tháng đó đã bấm Điền form báo cáo, "Chưa nộp trường" nếu chưa, và "Có thay đổi chưa lưu" khi đang sửa. Trong danh
sách thư mục, tháng đã mở form có biểu tượng thư mục đánh dấu màu xanh. Dữ liệu lấy từ lần mở form gần nhất của tháng
(`GET /api/monthly/school-forms`, admin và root). Google không báo lại việc bấm Gửi, nên đây là lần mở form.

## Cập nhật 07/11/2026: giải trình chấm công

Tab "Giải trình chấm công" (`/reporter/attendance`, chỉ admin) trình bày giống Báo cáo tháng: bên trái là thư mục 12 tháng của
một năm (nút chuyển năm), bên phải là nội dung của tháng đang chọn. Trang mở sẵn tháng trước.

Kéo thả file `.xlsx` chấm công vào bất kỳ đâu trên trang (hoặc bấm để chọn file). Hệ thống lấy các dòng có cột Ghi chú (giải
trình), gom theo từng thành viên thành mỗi người một dòng, ví dụ
`Nguyễn Đức Vũ (80419): ngày 03/10, 31/10: đi dạy; ngày 10/10: quên checkout.`
Sáu lý do quy định được viết thống nhất; ghi chú khác giữ nguyên chữ. Nội dung được lưu ngay vào đúng tháng của file (bảng
`attendance_forms`, một dòng mỗi tháng), nên lần sau mở tab thì tháng đó đã để sẵn. Tháng đã có nội dung khác thì hỏi trước khi thay.
Nội dung sửa được, bấm Lưu để giữ.

Nút "Điền form giải trình" lưu nội dung đang thấy, ghi lúc mở, rồi mở form của trường với Tháng, Đơn vị và Nội dung đã điền sẵn.
Form bắt đăng nhập Google và tick ô Email nên ứng dụng không tự gửi: người dùng kiểm tra rồi bấm Gửi. Thư mục tháng hiện "đã mở
form" sau lần đó. File Excel không được lưu. API: `GET /api/attendance`, `POST /api/attendance` (đọc file),
`PUT /api/attendance/{YYYY-MM}`, `POST /api/attendance/{YYYY-MM}/open`. Cấu hình form nằm trong `.env.example`.

## Cập nhật 07/11/2026: trạng thái mặc định, mail trùng, nhập nhiều loại và CSV

- **Trạng thái mặc định.** Mail không ghi trạng thái được để **Accepted** cho mọi loại trừ báo cáo tháng. Dữ liệu cũ "Chưa rõ" được đổi một lần khi khởi động. Bản ghi được đánh dấu `statusAssumed` nên phân biệt được với trạng thái thật; ai lưu báo cáo bằng tay thì dấu này mất. Mail có tiêu đề nói bài bị từ chối (rejected, withdrawn, not accepted, từ chối) vẫn giữ "Chưa rõ". Trạng thái không ảnh hưởng nội dung báo cáo tháng và form trường.
- **Mail trùng.** Mail mới trùng tên với một báo cáo đã có (cùng loại, không phân biệt hoa thường và dấu câu) được để riêng, chưa tính KPI, không gửi biên nhận. Người gửi nhận mail hỏi kèm link riêng 30 ngày, chọn: bỏ mail mới, giữ cả hai, hoặc thay bản đã có (chỉ khi chính họ gửi bản đó và admin chưa kiểm tra). Admin xử lý thay ở tab **Mail trùng**. Không áp dụng cho báo cáo tháng, mail thiếu tên, và mail trước mốc `reply_since`. Các cặp trùng đã có từ trước không bị đụng tới.
- **Nhập công trình** nhận cả Đề tài, NCS, Seminar, Giải thưởng, không chỉ bài báo.
- **Nhập CSV** (admin, nút trên Quản lý KPI): tải file, xem kết quả kiểm tra từng dòng, rồi mới thêm. Nhận file UTF-8 dấu phẩy, chấm phẩy hoặc tab; chấp nhận tên cột tiếng Việt và tên cột của file Xuất CSV. Dòng lỗi và dòng trùng bị bỏ qua, không chặn các dòng còn lại.
- Biểu đồ KPI là cột chồng theo hạng (Q1–Q4, A*–C, Unranked), tab Thành viên có số bài tạp chí/hội nghị và số bài theo hạng của từng người.

## Cập nhật 28/09/2026: thành viên tạm vắng và nhập công trình thủ công

- Tăng cỡ chữ chú thích thống kê và biểu đồ. Bảng công trình theo thứ tự Thành viên → Công trình / hoạt động → Loại → Ngày nhận → Trạng thái → Thao tác.
- Admin mở **Nhập công trình**, chọn thành viên rồi tạo/sao chép link. Thành viên có thể tạo link cho chính mình. Link dùng trong 30 ngày, không yêu cầu đăng nhập; chỉ cho phép thêm bài báo có người nhận trong danh sách tác giả.
- Email phản hồi và email tổng hợp gửi tới địa chỉ thành viên đã đăng ký tự đính kèm link riêng. Người nhận ngoài danh bạ không được cấp link. Không gửi thêm thư chỉ vì cập nhật code.
- Nhập từng công trình với ngày kết quả thực tế. Index/Ranking chưa biết để trống sẽ được ghi nhận thiếu thông tin, không tự suy đoán. UUID lần gửi và tên công trình/venue chống tạo trùng; email đến sau không làm tăng số công trình duy nhất.
- Bản nháp tháng tự cập nhật theo dữ liệu mới, giữ các sửa tay có thể ghép an toàn. Bản nháp cũ không có dữ liệu nền được lưu riêng để đối chiếu. Giao diện kiểm tra thay đổi mỗi 15 giây và khi quay lại tab; không ghi đè lúc đang nhập.

### Tạm vắng

Mặc định Chế Quang Huy (ID 7) tạm dừng KPI từ **09/2026** và ngưng nhận email hệ thống trong thời gian tạm vắng. Tài khoản, danh bạ và lịch sử trước tháng này được giữ; công trình chung vẫn tính cho đồng tác giả đang tham gia.

Cấu hình `MEMBER_PAUSES_JSON` trong `.env` nếu muốn đổi khoảng thời gian. Ví dụ vắng tháng 09–11/2026, trở lại tháng 12:

```dotenv
MEMBER_PAUSES_JSON={"7":{"from":"2026-09","until":"2026-11"}}
```

`until` là tháng cuối tạm vắng (bao gồm tháng đó); `null` nghĩa là chưa ấn định ngày trở lại. Giữ khoảng thời gian này sau khi trở lại để thống kê lịch sử nhất quán. Recreate api và worker sau khi sửa `.env`.

### Cài trên Docker hiện tại (máy 192.168.28.17 từ 11/11/2026)

App chạy trên **192.168.28.17**, cùng dải mạng với máy chạy web công khai 192.168.28.16. Máy này không gắn NAS, nên code là một bản
chép ở `/home/mmlab/mmlab-reporter`; dữ liệu (`/home/mmlab/reporter-data/data`) và secrets (`/home/mmlab/reporter-data/secrets`) nằm
trên ổ của chính máy đó, nên máy khởi động lại thì app chạy ngay. Tài khoản đăng nhập thuộc nhóm docker nên không cần sudo:

```bash
ssh mmlab@192.168.28.17
cd /home/mmlab/mmlab-reporter
deploy/reporter-2817.sh up -d --build api worker    # build lại sau khi sửa code
deploy/reporter-2817.sh ps                          # xem trạng thái
deploy/reporter-2817.sh logs --tail 50 worker       # xem log
```

Sửa code ở repo trên NAS thì phải chép sang máy đó rồi mới build:

```bash
rsync -a --delete --exclude .git --exclude data --exclude secrets --exclude node_modules \
  ./ mmlab@192.168.28.17:/home/mmlab/mmlab-reporter/
```

Máy 28.17 có `docker-credential-secretservice`, nên qua SSH mọi lệnh pull/build hỏng với `org.freedesktop.secrets was not provided`;
script đã đặt sẵn `DOCKER_CONFIG` trỏ vào một file chỉ chứa `{"auths":{}}` (có thêm khóa `credsStore` rỗng thì vẫn hỏng).

`compose.reporter.yaml` bắt buộc khai báo `REPORTER_DATA` và `REPORTER_SECRETS`: lệnh compose cũ chạy trên máy khác sẽ dừng ngay với
thông báo, không khởi động thêm một worker thứ hai (hai worker thì mỗi mail gửi hai lần). Bản cài cũ trên 192.168.20.245 và
192.168.20.154 chỉ đang stop, đừng khởi động lại.

Gateway mở cả cổng 1122 và **8088**. Thiết bị mạng giữa dải 28.x và 20.x vứt bỏ cổng 1122 (và 1221, 18080, 30000) theo cả hai chiều
trong khi các cổng khác đi qua trong 5–8 ms, nên nginx trên 28.16 trỏ vào `http://192.168.28.17:8088`.

### File bài báo nộp trường, DOI và mã GV/MSSV (17/12/2026)

Trường nhập bài báo bằng file `mau_import_bai_bao.xlsx` (bản mẫu nằm ở `backend/templates/`). Ở trang Quản lý KPI, nút **Xuất →
File bài báo nộp trường (Excel)** ghi đúng file đó, cột nào ra cột đó, cho những bài báo đang hiện trong bộ lọc; một bài nhiều
người báo cáo thành một dòng, người phụ trách đứng đầu (tác giả chính tính KPI). Ai đăng nhập cũng xuất được.

Để điền được file, bài báo có thêm các trường: **DOI, link tham chiếu (khi chưa có DOI), ngày xuất bản, Vol/No/pp, link PDF, tên tiếng Việt, UIT tài trợ, thông tin
khác** — sửa trong form Sửa báo cáo (admin, hoặc thành viên với bài của mình). Nhập CSV nhận thêm cột `DOI`. Hai cột giống nhau
cho mọi bài (Lĩnh vực, Mã nhóm nghiên cứu — mặc định `PTNMMLAB`) nằm ở tab Cấu hình, nhóm **File bài báo nộp trường**.

DOI: bấm **Lấy thông tin từ DOI** trong form Sửa. App hỏi doi.org, nơi trả lời cho mọi nơi cấp DOI (Crossref, DataCite của arXiv và
Zenodo, mEDRA…), rồi điền venue, Vol/No/pp và ngày xuất bản vào ô còn trống.

Worker mỗi ngày tự tìm theo tên bài cho bài Accepted/Published trong ba năm gần nhất chưa có DOI, tối đa 20 bài một lần: hỏi
Crossref trước, không thấy thì hỏi OpenAlex. Chỉ nhận khi tên bài trùng gần như tuyệt đối. Bài không có DOI (CVF open access,
workshop…) mà OpenAlex biết thì lưu trang của bài vào **Link tham chiếu**; DOI arXiv tự tìm được chỉ lưu thành link arxiv.org/abs/…, vì đó là
bản preprint. Bài chưa thấy gì thì 30 ngày sau tìm lại, bài mới có link thì 90 ngày sau tìm lại DOI. Kết quả tự tìm ghi
`doiSource`/`refSource: auto` và `foundBy` (Crossref/OpenAlex); người mở form Sửa rồi lưu thì thành `checked`. DBLP không dùng được:
API của DBLP chặn truy cập tự động bằng trang kiểm tra bot.

Quét Gmail mỗi phút dựng lại các bài chưa ai sửa từ mail; các trường trên (`paper_extra.CARRIED`) được giữ lại qua mỗi lần quét.
Trước 18/12/2026 chúng bị xóa sau mỗi lần quét nên DOI tự tìm chỉ còn trên bài đã có người sửa.

Mã GV / MSSV của từng thành viên (cột Tác giả GV và Tác giả SV/HV) do admin gõ một lần trong **Quản lý thành viên**. Ai chưa có mã
thì sau khi xuất app báo tên để bổ sung; dòng bài báo vẫn được ghi, chỉ thiếu mã.

### Cấu hình trong app (10/12/2026)

Admin vào tab **Cấu hình** để đổi link và ngày giờ mà không phải sửa `.env` rồi build lại. Những gì lưu ở đây được ghi vào
bảng `app_config` và có hiệu lực sau vài giây, cho cả api lẫn worker:

| Nhóm | Tham số |
|---|---|
| Link | form báo cáo nộp trường và mã ô của nó, tên + mã đơn vị, form giải trình chấm công và mã ô, link hướng dẫn gửi báo cáo, link Google Sheet KPI |
| Ngày giờ | thứ và giờ gửi báo cáo tổng hợp, nhắc thành viên trước mấy ngày, giờ nhắc nộp form trường, bao lâu đọc email một lần |
| Người nhận | ai nhận mail nhắc nộp form trường, CC thêm |
| File bài báo nộp trường | lĩnh vực và mã nhóm nghiên cứu ghi vào file Excel nộp trường |

Thứ tự ưu tiên: **giá trị admin lưu → biến trong `.env` → giá trị mặc định trong mã nguồn**. Lưu đúng bằng giá trị mặc định
thì dòng đó bị xóa và `.env` quyết định trở lại, nên không bao giờ kẹt. Giá trị sai (link không phải viewform, link điền sẵn
thiếu câu, giờ ngoài 0–23…) bị từ chối ngay, không lưu gì cả. Trang này cũng hiện hai mốc gửi kế tiếp tính theo
ngày giờ vừa đặt.

Trang không có dòng giải thích nào và không có phần mã ô (18/12/2026): admin chỉ dán link form. Khi Lưu một link của form
**khác** form đang dùng, app tự lấy mã ô (`entry.<số>`) phía sau (`backend/form_entries.py`, chỉ đọc, không gửi gì):
form ai cũng mở được (form giải trình) thì đọc thẳng trang form; form cần đăng nhập UIT (form báo cáo nộp trường) thì báo lỗi
và cần dán **link điền sẵn** (ba chấm → Lấy link điền sẵn, điền đủ mọi câu) vào chính ô link; app lấy mã theo thứ tự câu và
chỉ lưu phần link sạch. Link mới của cùng một form giữ nguyên mã cũ.

### Địa chỉ trang (17/11/2026)

Địa chỉ chính thức là **https://mmlab.uit.edu.vn/reporter**. `PUBLIC_BASE_URL` trỏ vào đó nên link trong mail dùng địa chỉ này.
`https://flycody.cloud/reporter` (tunnel Cloudflare) chỉ còn chuyển hướng 302 sang địa chỉ mới, giữ nguyên đường dẫn và phần `#…` nên
link đã gửi trong mail (sống 30 ngày) vẫn bấm được; người đến từ đó thấy một dòng báo địa chỉ mới. Giữ tunnel khoảng 30 ngày rồi tắt,
lúc đó mới bỏ `flycody.cloud` khỏi `APP_ORIGIN`.

Đổi địa chỉ thì nhớ hai chỗ ngoài repo: thêm `https://mmlab.uit.edu.vn` vào **Authorized JavaScript origins** của OAuth client (đăng
nhập Google), và đổi script property `APP_URL` của Apps Script đồng bộ Google Sheet.

Gateway và tunnel không gắn file lẻ từ NAS: khi máy khởi động, NAS gắn sau Docker vài phút, container gắn file lẻ không tạo được và Docker không thử lại (Cloudflare báo Error 1033). Cấu hình nginx được build vào image `mmlab-reporter-gateway:local`; sửa `nginx.reporter.conf` xong thì chạy `up -d --build --no-deps gateway`. Token tunnel nằm ở `secrets/tunnel/cloudflare_token.txt`; nếu NAS chưa sẵn sàng, cloudflared thoát và Docker chạy lại cho đến khi đọc được token.

`Dockerfile.reporter` đã build frontend với base `/reporter/`. Kiểm thử: `PYTHONPATH=backend python -m pytest backend/tests`; frontend: `cd frontend && npm ci && npm run build -- --base=/reporter/`.


## Giao diện trắng và email chung (29/09/2026)

- Ba trang chính: Quản lý KPI (`/reports`), Thành viên (`/member`), Nộp báo cáo (`/monthly`). Đường dẫn `/dashboard` cũ chuyển về Quản lý KPI; `/documents` chuyển về Nộp báo cáo. Paper là bộ lọc mặc định.
- Bảng paper có các cột theo mẫu Excel: người phụ trách, tiêu đề, loại, ngày, vai trò, tác giả, venue, index, ranking, trạng thái; CSV có thêm STT. Nhấp vào vùng trống của hàng để xem, nhấp đúp nội dung trong popup để sửa; nút Sửa vẫn hỗ trợ bàn phím và điện thoại. Ngày nhận Gmail được giữ làm mốc nguồn.
- Thống kê phân biệt bài tạp chí và hội nghị theo ranking khai báo. Q1–Q4/Q-Unranked là tạp chí; A*/A/B/C/C-Unranked là hội nghị. Chưa rõ loại được hiển thị riêng; không tự suy đoán venue/index.
- Mail nhắc và digest tháng dùng **một email chung** cho các thành viên đang tham gia (mặc định 11 người, không có anh Huy). Các thư cùng tháng dùng Message-ID/In-Reply-To/References để nối thread. Email phản hồi việc nhận bài/báo cáo cá nhân vẫn reply đúng người gửi.
- Email chung không chứa link riêng có quyền nhập bài của một thành viên; thay bằng link đăng nhập để mỗi người tự lấy link của mình.
- Admin vào **Nộp báo cáo → Xem email nhắc báo cáo**: email hiện ra như thư Gmail, nhấp đúp vào người nhận, tiêu đề hoặc nội dung để sửa rồi bấm Gửi email. Thư ký tên người gửi (N.V.Tiệp khi `tiepnv` gửi). Tiêu đề và nội dung đã sửa được lưu (`workflow_settings`, khóa `reminder_text:<mailbox>`), số tháng tự đổi sang tháng sau; "Dùng lại nội dung mẫu" xóa bản đã lưu. Worker tự gửi đúng bản đó lúc 09:00 thứ Sáu trước thứ Hai cuối tháng (gửi bù nếu worker dừng, nhưng không sau giờ gửi bản tổng hợp, và không gửi nếu tháng đó admin đã gửi nhắc). Hai bản tổng hợp vẫn tự gửi theo lịch thứ Hai cuối tháng, ký MMLab Bot, trả lời trong cùng thread.
- Ngày cuối tháng (30, 31; tháng 2 là 28/29), 09:00: worker gửi riêng thầy Tiệp (`SCHOOL_REMINDER_TO`, mặc định `tiepnv@uit.edu.vn`) một mail nhắc nộp báo cáo cho trường, CC `SCHOOL_REMINDER_CC` (mặc định `23560056@gm.uit.edu.vn`), kèm link trang Báo cáo tháng. Gửi một lần mỗi tháng; không gửi nếu form trường của tháng đó đã được mở. Trường vẫn không nhận email nào.
- Trường không nhận email: báo cáo gửi trường chỉ nộp qua form Google (nút **Điền form báo cáo** mở thẳng form ở tab mới với các ô đã điền sẵn; admin kiểm tra rồi tự bấm Gửi trong form). Mỗi lần mở form, hệ thống tự ghi lại các ô đã điền, ai mở và lúc nào; chỉ root xem được ở Báo cáo tháng → **Lịch sử mở form nộp trường** (Google không báo lại việc bấm Gửi, nên đó là lần mở form chứ không phải xác nhận đã gửi). Bản xem trước email hết hạn sau 10 phút; nội dung hoặc danh sách người nhận thay đổi thì phải xem trước lại.
- Cùng bản báo cáo/người nhận được xếp hàng một lần. Nếu SMTP trả về kết quả không chắc chắn hoặc chỉ chấp nhận một phần người nhận, không tự gửi lại toàn bộ. Các dòng pending của lịch gửi cũ được gộp; dòng đã gửi hoặc không rõ kết quả không được gửi lại.
- Mục **Đối chiếu KPI trong phần Sẽ** giải thích dòng nào có số lượng/mốc để tổng hợp, dòng nào cần làm rõ hoặc chỉ giữ ở Báo cáo chi tiết. Báo cáo tổng hợp chỉ cộng bài báo, đề tài và NCS đủ căn cứ.
- Tất cả thao tác gửi thật cần `MAIL_MODE=smtp`. Bấm xem trước không tạo email trong hàng đợi.
