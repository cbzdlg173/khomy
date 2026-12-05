# khomy – Đối chiếu tracking kho Mỹ (phần chạy trên VPS)

Hệ thống kéo dữ liệu từ các file Google Sheet của kho (Jen, Hana, noname, hàng về VN), lưu vào Postgres,
xử lý đối chiếu và gửi kết quả về Google Sheet "Theo dõi chuyến".

**Trạng thái hiện tại: Bước 1 – kéo nguyên văn dữ liệu lên VPS lúc 5:00, 6:00, 8:00, 9:00 và 11:00 mỗi ngày, lưu lịch sử dòng kho xóa, có giao diện web.**
(Bước 2: đối chiếu, Bước 3: gửi kết quả về Sheet + API tra cứu – sẽ thêm sau.)

## Cấu trúc

```
khomy/
  khomy/config.py      đọc cấu hình từ .env
  khomy/sheets.py      đọc Google Sheet bằng tài khoản dịch vụ
  khomy/transform.py   chuẩn bị dữ liệu (bỏ dòng trống, đổi ngày file VN, dấu vân tay tab)
  khomy/db.py          ghi vào Postgres
  khomy/ingest.py      chương trình chính: python -m khomy.ingest
  khomy/lich_su.py     so lần trước/lần này: giữ 'thấy lần đầu', tìm dòng kho đã xóa
  khomy/xu_ly_jen.py   bước 2: xử lý file kiểu Jen (kho/repack/chuyến) thành bảng theo dõi
  khomy/xu_ly.py       chạy bước 2 cho mọi file Jen, ghi bảng ket_qua: python -m khomy.xu_ly
  khomy/tong_quan.py   bước 3: tách dòng scan theo ngày của từng nguồn (đọc thẳng raw_dong) cho trang Tổng quan
  khomy/tra.py         API tra tracking /api/tra (Sheet "Theo dõi chuyến" gọi vào)
  khomy/web.py         giao diện web: python -m khomy.web
  khomy/static/        trang giao diện
  sql/001_schema.sql   tạo bảng + 4 nguồn (chạy lại nhiều lần không sao)
  sql/002_tai_khoan.sql  thêm cột chọn tài khoản đọc cho từng nguồn
  sql/003_lich_su_va_nguon.sql  lịch sử dòng bị xóa + quản lý link nguồn
  sql/004_ket_qua.sql  bảng kết quả bước 2
  sql/kiem_tra.sql     câu lệnh kiểm tra nhanh
  apps_script/tra_tracking.gs  Apps Script tab "Tra" (dán vào file Theo dõi chuyến)
  tools/cap_quyen.py   cấp quyền đọc bằng tài khoản cá nhân (chạy 1 lần trên Windows)
  deploy/              file systemd (đọc 5h/6h/8h/9h/11h, web)
```

## Cách hoạt động của bước 1

- Mỗi lần chạy: đọc danh sách tab của từng file, đọc toàn bộ ô (đúng chữ hiển thị), bỏ dòng trống.
- Tính **dấu vân tay** (md5) từng tab. Tab không đổi so với lần trước thì **không ghi lại** (nhanh, nhẹ DB).
- Tab đổi thì thay toàn bộ dữ liệu tab đó trong một giao dịch (lỗi giữa chừng thì giữ bản cũ).
- Tab bị xóa khỏi file nguồn thì xóa khỏi DB.
- File **Hàng về VN**: cột ngày lưu dạng `yyyy-mm-dd` (đọc giá trị gốc), không phụ thuộc kiểu hiển thị tháng/ngày.
- Ký tự ẩn của máy scan (giữa `420+ZIP` và tracking) được giữ nguyên.
- Mỗi lần chạy ghi nhật ký vào `lan_chay`, chi tiết từng tab vào `lan_chay_tab` (giữ 30 ngày).
- Một nguồn lỗi (ví dụ chưa được chia sẻ) không làm hỏng các nguồn khác.
- Mỗi dòng có **thấy lần đầu** (`raw_dong.lan_dau_thay`): lúc hệ thống thấy dòng đó lần đầu. Dòng bị dời
  chỗ hay chuyển tab vẫn giữ mốc cũ.
- **Dòng kho xóa** (`dong_da_xoa`): dòng có ở lần đọc trước mà lần này biến mất khỏi tab của nó thì được lưu
  lại nguyên văn, kèm `con_o_tab` = các tab khác vẫn còn mã đó (vd. dòng scan bị xóa sau khi hàng đã lên tab
  chuyến H7). `con_o_tab` rỗng = mã đã mất hẳn khỏi file. Dòng thêm rồi xóa giữa hai lần đọc thì không thấy.

Bảng chính:

| Bảng | Nội dung |
|---|---|
| `nguon` | 4 nguồn: tên, kiểu (JEN/HANA/NONAME/VN), ID file, bật/tắt |
| `raw_dong` | nguyên văn từng dòng: nguồn, tab, số dòng gốc, mảng ô |
| `raw_tab` | mỗi tab: số dòng, dấu vân tay, lúc nội dung đổi, lúc đọc gần nhất |
| `dong_da_xoa` | dòng kho đã xóa (giữ mãi) |
| `lan_chay`, `lan_chay_tab` | nhật ký |

## Hai bản: prod (thật) và staging (thử)

| | prod | staging |
|---|---|---|
| Thư mục | `/opt/khomy/prod` | `/opt/khomy/staging` |
| Nhánh git | `main` | `dev` |
| Database | `khomy` | `khomy_staging` |
| Web | `khomy-web@prod`, công khai http://103.163.219.238:8092 | `khomy-web@staging`, cổng 8091, chỉ qua tunnel |
| Đọc 5h/6h/8h/9h/11h | `khomy-ingest@prod.timer` (bật) | **không có timer** |

- Hai bản dùng chung khóa Google ở `/opt/khomy/secrets`. Mỗi bản có `venv` và `.env` riêng, cùng mật khẩu web.
- Staging không tự đọc dữ liệu. Nút **Chạy ngay** ở staging vẫn đọc Google Sheet nhưng chỉ ghi vào
  `khomy_staging`, không đụng tới prod.
- Muốn thử với dữ liệu mới nhất của prod: `bash /opt/khomy/staging/deploy/sao_chep_du_lieu.sh`
  (xóa và tạo lại `khomy_staging`, chép nguyên dữ liệu từ `khomy`, rồi chạy migration của dev).

Quy trình sửa:
1. Sửa code trên nhánh `dev` (máy Windows), push.
2. Trên VPS: `bash /opt/khomy/staging/deploy/deploy.sh staging` → mở cổng 8091 để thử.
3. Thử ổn thì merge `dev` vào `main` (`git push origin dev:main`), rồi push.
4. Trên VPS: `bash /opt/khomy/prod/deploy/deploy.sh prod` (chạy thêm `khomy.xu_ly`).

`deploy.sh` làm các việc: pull đúng nhánh → `pip install` → chạy mọi `sql/NNN_*.sql` theo thứ tự → restart web.
Script dừng ngay nếu `.env` trỏ sai DB (staging phải là `khomy_staging`, prod phải là `khomy`).

Mở web:
- **prod**: mở công khai **http://103.163.219.238:8092** (đăng nhập bằng `KHOMY_WEB_USER` / `KHOMY_WEB_PASSWORD`).
  `.env` của prod đặt `KHOMY_WEB_HOST=0.0.0.0`, `KHOMY_WEB_PORT=8092`; tường lửa phải mở cổng 8092.
- **staging**: chỉ nghe `127.0.0.1` (`KHOMY_WEB_HOST=127.0.0.1`), mở từ Windows qua tunnel (để cửa sổ PowerShell mở):
  `ssh -N -L 8091:127.0.0.1:8091 root@103.163.219.238` rồi vào **http://localhost:8091**.

## Cài đặt trên VPS (lần đầu)

Yêu cầu trước:
- Database `khomy` và role `khomy` đã tạo.
- Khóa tài khoản dịch vụ ở `/opt/khomy/secrets/google.json` (chmod 600).
- 4 file nguồn đã chia sẻ quyền **Người xem** cho email tài khoản dịch vụ
  (`crawler-bot@crawl-real-estate.iam.gserviceaccount.com`).

```bash
# 1. Lấy code
cd /opt/khomy
git clone <link-repo-khomy> staging      # hoặc giải nén khomy.zip vào /opt/khomy/staging
cd /opt/khomy/staging

# 2. Môi trường Python riêng
python3 -m venv venv
venv/bin/pip install -r requirements.txt

# 3. Cấu hình
cp .env.example .env
nano .env            # sửa mật khẩu DB, đặt KHOMY_WEB_PASSWORD

# 4. Tạo bảng (chạy lại nhiều lần không sao, chạy đủ theo thứ tự)
for f in sql/001_schema.sql sql/002_tai_khoan.sql sql/003_lich_su_va_nguon.sql sql/004_ket_qua.sql; do
  psql -h localhost -U khomy -d khomy -v ON_ERROR_STOP=1 -f $f || break
done

# 5. Chạy thử một lần bằng tay
venv/bin/python -m khomy.ingest

# 6. Kiểm tra
psql -h localhost -U khomy -d khomy -f sql/kiem_tra.sql
```

Kết quả bước 5 đúng sẽ in 4 dòng dạng:
```
Tổng hợp kho c Jen (...): 2 tab, ~21400 dòng | ghi mới 2, ...
Kho Hana 7939 (...): ~20 tab, ~6300 dòng | ...
Hàng về VN (...): 2 tab, ~56300 dòng | ...
```

### Bật chạy tự động lúc 5:00, 6:00, 8:00, 9:00 và 11:00

```bash
cp deploy/khomy-ingest@.service deploy/khomy-ingest@.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now khomy-ingest@prod.timer

# xem lịch và nhật ký
systemctl list-timers | grep khomy
journalctl -u khomy-ingest@prod -n 50 --no-pager
```

Tắt: `systemctl disable --now khomy-ingest@prod.timer`. Chỉ bật timer cho **prod**, staging không có timer.

## Lỗi thường gặp

| Lỗi | Nguyên nhân / cách xử lý |
|---|---|
| `HttpError 403 ... The caller does not have permission` | File chưa chia sẻ cho email tài khoản dịch vụ |
| `HttpError 403 ... Sheets API has not been used` | Chưa bật Google Sheets API trong dự án Google Cloud |
| `password authentication failed for user "khomy"` | Sai mật khẩu trong `.env` |
| `Đang có một lần kéo khác chạy, bỏ qua lần này` | Bình thường: lần trước chưa xong |

## Đọc bằng tài khoản Google cá nhân (fastmuaho)

Dùng khi file kho để chế độ "Bị hạn chế" và chỉ fastmuaho xem được (không chia sẻ được cho bot).
Mỗi nguồn chọn tài khoản đọc ở cột `nguon.tai_khoan`: `bot` (tài khoản dịch vụ) hoặc `user` (fastmuaho).

Cài một lần:
1. Google Cloud (dự án crawl-real-estate) → **APIs & Services → OAuth consent screen**: loại *External*,
   điền tên app (vd `khomy`), email hỗ trợ; ở phần *Publishing status* bấm **Publish app** (In production)
   để mã đăng nhập không hết hạn sau 7 ngày. App chưa xác minh vẫn dùng được cho tài khoản của mình
   (sẽ có màn hình cảnh báo, bấm *Advanced → Go to khomy (unsafe)*).
2. **APIs & Services → Credentials → Create credentials → OAuth client ID** → loại **Desktop app** → tải JSON,
   đổi tên thành `client_secret.json`.
3. Trên máy Windows, để `client_secret.json` cạnh `tools/cap_quyen.py`, chạy:
   `pip install google-auth-oauthlib` rồi `python tools/cap_quyen.py` → đăng nhập **fastmuaho**, bấm Cho phép.
4. Chép `fastmuaho_token.json` lên VPS: `scp fastmuaho_token.json root@<VPS>:/opt/khomy/secrets/`
   rồi `chmod 600 /opt/khomy/secrets/fastmuaho_token.json`.
5. Mở giao diện web → **Nguồn** → dòng Jen bấm **Thay file mới**, dán link file gốc, chọn tài khoản
   *fastmuaho*, bấm *Kiểm tra link* (phải hiện tên file + các tab) rồi *Thay file*. Làm tương tự cho noname.

Thu hồi quyền: myaccount.google.com → Bảo mật → Ứng dụng bên thứ ba → khomy → Xóa quyền truy cập.

## Bước 2: bảng xử lý file Jen

Sau mỗi lần đọc (5h/6h/8h/9h/11h hoặc *Chạy ngay*), mọi nguồn kiểu **JEN** đang bật được xử lý lại thành bảng
`ket_qua`, xem ở trang **Xử lý** trên web (lọc, tìm, tải Excel có màu). Chạy tay: `venv/bin/python -m khomy.xu_ly`.

Quy luật (chốt 04/12/2026):
- Tab kho: mỗi khối scan 3 cột = ngày về kho, tracking, tracking đổi. Cột tracking trống mà cột 3 có mã thì lấy cột 3.
- Tracking đổi: thêm một dòng ngay dưới, Note "Tracking đổi của …", cùng thông tin chuyến.
- Tab REPACK*: giờ repack. **Gộp** = dòng mã kiện ngắn (vd 10038) có loại hàng, ngay sau là các dòng
  tracking để trống loại hàng. **Tách** = dòng `<đuôi>-n` (vd 79477-1) sau dòng repack của tracking gốc.
  Số kiện tách = số mã `-n` trong REPACK. Kiện chưa có trong tab chuyến nào vẫn thành một dòng của tracking gốc:
  Note "Tách", Chuyến "Chưa xếp chuyến" (cam), track đóng chuyến = mã kiện, repack 1 = giờ repack kiện đó.
  Tab Tra: tra mã gốc → "tách 3 kiện – còn 1 kiện chưa xếp (662209-3)"; tra mã kiện → "kiện 3/3 của <tracking gốc>".
  Tracking gốc tìm lần lượt ở kho Jen → tab SCAN file 7939 → các tab noname (khớp đúng mã hoặc đuôi số, đuôi chỉ nhận
  khi duy nhất); thấy thì mọi kiện gắn vào tracking đó. Không thấy ở đâu: kiện đã lên chuyến là "Không scan", kiện chưa
  lên chuyến là một dòng riêng không tracking, Chuyến "Chưa xếp chuyến", Note "Tách, không có tracking gốc trong kho"
  (vẫn vào bảng chưa đóng, cột Số ngày tồn để trống vì không có ngày về kho).
- Tab chuyến = tab có dòng `V1`, `V2`… (mở thùng). Giữ nguyên tên tab. Dòng trống giờ lấy giờ dòng trên (tô tím).
- Khớp: đúng mã (kể cả 420+ZIP) → mã wm ngắn (6 ký tự đầu) → đuôi số (mã ngắn ≤10 ký tự khớp theo đủ độ dài,
  mã dài phải trùng 10 số cuối; chỉ nhận khi duy nhất và ngày về kho không sau ngày đóng chuyến).
- Dòng ghi chú cắt chuyến trong tab chuyến (vd "37KIEN 579.7KG", "18.35KG CIGAR", "87LAP, 26PHONE") được bỏ qua.
- Note: Tách / Gộp / wm (mã wm ngắn khớp mã đầy đủ khi đóng chuyến) / Tracking đổi của … / Không scan.
- Tô màu: xanh = khớp gián tiếp, cam = chưa xếp chuyến, đỏ = không scan, tím (ô ngày đóng) = giờ lấy dòng trên.
- noname: ngày (không giờ) ở tab VN của file noname.
- Hàng Hana chuyển sang Jen: mã ở chuyến Jen không có trong kho Jen thì tìm ở các tab SCAN của file Hana
  (khối 4 cột: ngày giờ, tracking, tracking phụ, ghi chú). Kho = "Hana", NgayVeKho = lần scan sớm nhất ở
  SCAN DAILY, Note "Hana chuyển sang <ngày ở tab Scan Giao Tri>", tô xanh dương.
  (Từ 05/12/2026 hiển thị Kho "7939 · Giao Tri", Note "7939 chuyển sang <ngày>".)

### Bước 2 – file 7939 (kho Hana, `khomy/xu_ly_7939.py`, chốt 05/12/2026)

Chạy sau các file Jen (cần `ket_qua` Jen), kết quả vào `ket_qua` cùng cột, xem ở trang Xử lý (chọn file "7939").
- Bỏ tab REPACK, NONAME, DANH SÁCH FILE. Tab kho = tab có chữ SCAN, khối 4 cột [ngày giờ scan, tracking,
  tracking phụ, ghi chú]; tracking phụ = tracking đổi. Mỗi lượt scan SCAN DAILY một dòng, Kho "7939 · SCAN DAILY 6".
- Scan Giao Tri = lô giao sang Jen: mã đã có ở SCAN DAILY thì chỉ ghi Note "Giao Tri 30/11"; mã chỉ có ở Giao Tri
  thì thành dòng Kho "7939 · Scan Giao Tri".
- Tab chuyến = tab có tiêu đề "Ngày đóng chuyến | Trackings | Loại hàng | Số Kg | Trackings phụ" (H1…H9, Drop…,
  ĐÓNG CHUYẾN…), dòng "Thùng N" mở thùng. Trackings phụ ở tab chuyến = tracking đổi của hàng khớp.
- Ô có khoảng trắng + chữ ("Phong Ta #451616", "1 thùng Phong Tạ Hà Nội", "Thùng nhỏ") là ghi chú, bỏ qua; ghi chú
  trong ngoặc không tính ("1ZA567Y40301470053 (thung 9)" vẫn là mã). Mã Shopee `spGllRkGRkF` là mã (chỉ file 7939).
- Thiếu ngày: lấy dòng trên (tô tím ô ngày); ô chỉ có giờ thì ghép ngày dòng trên; ngày gõ nhầm năm để nguyên.
- Khớp như Jen (đúng mã, 420+ZIP, wm, đuôi số, tracking phụ). Chuyến = tab chuyến 7939 → không có thì chuyến Jen
  (Note "chuyến Jen") → đã quét Giao Tri mà Jen chưa có mã: Chuyến "Đã giao Jen 30/11", Kho "7939 → Jen",
  Note "Jen chưa scan, giao 30/11", Ngày đóng = lúc giao, màu xanh ngọc → Jen đã có mã nhưng chưa xếp: Chuyến
  "Đã giao Jen", Note "Jen đã scan, chưa xếp" → còn lại "Chưa xếp chuyến". Dòng chuyến không có lượt scan → "Không scan".
- Phía file Jen: hàng 7939 lên chuyến Jen mà kho Jen không scan: Kho "7939 · Giao Tri", Note "7939 chuyển sang <ngày>"
  (trước đây là "Hana"). Tab kho "7939" của file Jen giữ tên "7939".

## Giao diện web

Chạy nền trên VPS, có mật khẩu (`KHOMY_WEB_USER`, `KHOMY_WEB_PASSWORD` trong `.env`). Địa chỉ nghe lấy từ
`KHOMY_WEB_HOST` (mặc định `127.0.0.1` = chỉ qua tunnel; prod đặt `0.0.0.0` để mở công khai).

```bash
cp deploy/khomy-web@.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now khomy-web@prod khomy-web@staging
```

Cổng lấy từ `KHOMY_WEB_PORT` trong `.env` (prod 8092, staging 8091). Cách mở: xem mục "Hai bản".

Các trang:
- **Xử lý**: bảng theo dõi từng tracking (bước 2), lọc chưa xếp chuyến / không scan…, tải Excel.
- **Tổng quan** (bước 3):
  - Đầu trang 1 dòng "Đọc lúc 11:00 05/12 – không lỗi" (có lỗi thì chữ đỏ, bấm xem) + nút *Chạy ngay*.
  - Mỗi nguồn đang bật một thẻ: "Dữ liệu mới nhất: <ngày> – N tracking" và "ngày trước đó". Ngày lấy theo
    cột ngày scan trong sheet (không theo giờ VPS đọc); "ngày trước đó" = ngày gần nhất trước đó có dữ liệu;
    N = số mã khác nhau. Nút ‹ › xem ngày khác. Bấm thẻ mở bảng *Ngày scan | Tracking | Tracking phụ | Sheet*
    (đủ mọi dòng, sắp theo giờ scan; ngày không có giờ thì hiện đúng như sheet), có Tải Excel.
    - Kho 7939 (Hana): mọi tab có chữ SCAN, khối 4 cột [ngày giờ, tracking, tracking phụ, ghi chú]; mã ở cả
      SCAN DAILY và Scan Giao Tri ra 2 dòng.
    - Jen (VMC…): tab kho (không REPACK, không tab chuyến), khối 3 cột; Tracking phụ = tracking đổi.
    - NONAME: tab VN, cột ngày + tracking + mã thứ 2.
    - Hàng về VN: thẻ đơn giản (số dòng, giờ đọc).
    - Ngày sau hôm nay + 1 (gõ nhầm năm) bị bỏ. Kết quả tách được nhớ trong web, chỉ tính lại khi dữ liệu nguồn đổi.
  - Bảng *Tracking chưa đóng chuyến* (từ `ket_qua` file Jen + 7939, chuyến = "Chưa xếp chuyến" hoặc Kho "7939 → Jen",
    bỏ dòng "Tracking đổi của…"): Tracking | Tracking đổi | NgayVeKho | Kho | Số ngày tồn | Note | repack 1 | Nguồn,
    tồn lâu nhất lên đầu, Tải Excel. Hàng "7939 → Jen" (đã giao Jen, Jen chưa scan) tính tồn từ ngày giao.
- **Tìm mã**: tìm một mã trong tất cả file, cả những dòng kho đã xóa.
- **Dữ liệu**: xem nguyên văn từng tab, có lọc và phân trang.
- **Dòng đã xóa**: lọc theo nguồn, chỉ mã mất hẳn, tìm mã.
- **Nguồn**: thêm nguồn, đổi tài khoản đọc, tắt/bật, **Thay file mới**.
- **Nhật ký**: các lần đọc, chi tiết từng tab.

## API tra tracking + tab "Tra" trong Sheet "Theo dõi chuyến"

### API `/api/tra`

- `GET /api/tra?ma=A,B,C` hoặc `POST /api/tra` với `{"ma": ["A", "B", ...]}`, tối đa 2000 mã/lần.
- Header `X-API-Key: <key>`. Key nằm trong `.env`: `KHOMY_API_KEYS=key1,key2` (nhiều key cách nhau dấu phẩy).
  `/api/tra` không hỏi mật khẩu web; các trang khác vẫn hỏi.
- Khớp như bước 2 (bỏ ký tự ẩn/khoảng trắng, 420+ZIP, wm ngắn, đuôi số, tracking đổi, cả mã ở dòng Không scan).
  Tra lần lượt:
  1. `ket_qua` của mọi file Jen, cả file đã lưu trữ; có ở nhiều file thì lấy file mới nhất, các file còn lại
     ghi ở `cung_co_o`.
  2. `ket_qua` file 7939, dòng có chuyến là tab chuyến 7939 → "Đã lên chuyến 7939 H8 (30/11/26)" (tên dạng H8 …) hoặc
     "Đã lên chuyến 7939 Drop 29/10 180.15 V60".
     Mã đã có chuyến Jen trong ket_qua thì vẫn lấy chuyến Jen.
  3. Dòng 7939 chưa lên chuyến → "Đang ở kho 7939 (scan 24/09)[, đã chuyển sang Jen 30/11/2026], chưa đóng chuyến".
  4. Dòng kho đã xóa: xóa khỏi tab chuyến 7939 vẫn báo đã lên chuyến 7939; còn lại "Không tìm thấy (kho đã xóa khỏi tab …)".
  5. Vẫn không thấy → các tab **VN, MY, AMAZON CASE, RETURN SENDER, HOLD** (`TAB_NONAME` trong tra.py; tab mới phải
     kiểm bố cục rồi thêm tay) của các file NONAME đang bật (cột B, C), chỉ khớp **đúng mã** (cả 420+ZIP, không
     khớp đuôi số / wm) → "Ở noname", Note "NONAME 2026 – tab RETURN SENDER dòng 12" (số dòng thật trên sheet), NgayVeKho = cột A
     (HOLD có dòng chỉ có mã ở cột C, không ngày).
- Mỗi mã trả `trang_thai`, `loai` (da_dong / tach / chua_xep / hana / khong_scan / noname / khong_thay), `nguon`, `dong`
  (các dòng ket_qua) và `hien_thi` (các cột tab Tra, xem dưới). POST trả đúng thứ tự mã gửi lên, kể cả ô trống.
- Chỉ mục khớp nhớ trong web, dựng lại khi `ket_qua_tong.luc` hoặc dữ liệu 7939 / NONAME đổi.

**Tạo key** (staging và prod dùng 2 key khác nhau):

```bash
cd /opt/khomy/prod     # hoặc staging
K=$(venv/bin/python -c "import secrets;print(secrets.token_urlsafe(32))")
printf '\nKHOMY_API_KEYS=%s\n' "$K" >> .env && systemctl restart khomy-web@prod
echo "$K"              # chép key này để nhập vào Sheet, xong đóng terminal
```

Đổi key (khi lộ): sửa dòng `KHOMY_API_KEYS` trong `.env`, restart web, nhập lại key trong Sheet (Kho Mỹ → Cài đặt).

**Thử bằng curl** (trên VPS; staging dùng cổng 8091):

```bash
K=$(grep '^KHOMY_API_KEYS' .env | cut -d= -f2- | cut -d, -f1)
curl -s -H "X-API-Key: $K" "http://127.0.0.1:8092/api/tra?ma=1Z1610XX0396802899,R72103"
```

### Tab "Tra" (Apps Script)

Người có quyền sửa file "Theo dõi chuyến" dán tracking vào cột A (từ dòng 2) của tab **Tra**, kết quả tự hiện:

A Mã tra | B Trạng thái | C Note | D NgayVeKho | E Kho | F Chuyến | G Ngày đóng chuyến | H track đóng chuyến |
I repack 1 | J Thùng | K Cập nhật lúc (giờ tra)   (cột noname bỏ 05/12/2026: dán script mới rồi chạy
"Kho Mỹ → Làm lại tiêu đề + tra lại tất cả")

- B 5 giá trị: **Đã về VN** (xanh đậm, chữ trắng; ưu tiên cao nhất: mã có trong file "Hàng về VN", khớp đúng mã;
  C đầu tiên "về VN 26/11/2026 – V65+H6", thêm "kho chưa scan chuyến" nếu kho chưa xếp / không tìm thấy / ở noname),
  **Đã đóng chuyến** (xanh lá; cả Jen, 7939, tách, gộp, Không scan đã lên chuyến),
  **Chưa xếp chuyến** (cam; gồm hàng đang ở kho 7939 chưa lên chuyến; tách/2 kho mà còn kiện chưa xếp cũng vào đây),
  **Ở noname** (tím nhạt; chỉ có ở file NONAME: C "NONAME 2026 – tab VN dòng 441", D = ngày giờ cột A,
  E "Noname"; nhiều dòng thì mỗi dòng một dòng trong ô), **Không tìm thấy** (đỏ).
- C Note: mọi chi tiết, mỗi ý một dòng: mã cặp (tra mã chính → mã đổi / tracking phụ, tra mã đổi → mã chính;
  tra bằng đuôi/wm/thiếu 420 → mã đầy đủ), "tồn N ngày", "tách 3 kiện", "gộp kiện 10038", "wm", "Không scan",
  "Đang ở kho 7939 (scan 24/09)", "kho đã xóa ngày …", "cũng có ở VMC 8/2026".
- F Chuyến: chuyến 7939 ghi "7939 H8 (30/11/26)" / "7939 Drop 29/10 180.15 V60".
- H track đóng chuyến: mã kho scan lúc đóng chuyến (vd tra Z78533 → z78533E4107; tách → 943379-1, 943379-2…);
  chuyến 7939 thì là mã như trong tab chuyến 7939.
- Mã nhiều dòng (2 kho, tách nhiều kiện): mỗi dòng một giá trị trong cùng ô (dòng trùng bỏ); cột nào mọi dòng giống
  nhau (vd cùng chuyến V68) thì chỉ hiện 1 lần.
- Phần hiển thị do API tính sẵn (trường `hien_thi`); `trang_thai`/`loai`/`dong` của API vẫn đầy đủ như cũ.
- Ghi chú ô A1: "Dữ liệu cập nhật lúc …". Xóa mã ở cột A thì kết quả dòng đó tự xóa. Người khác chỉ sửa được cột A;
  menu "Kho Mỹ" chỉ chủ file thấy. Cột A tự đặt dạng văn bản; ô nào vẫn bị Sheets đổi thành số (9.4E+21) thì báo
  lỗi đỏ để dán lại.
- Đổi bố cục cột (sau khi dán script mới): **Kho Mỹ → Làm lại tiêu đề + tra lại tất cả**.

Chỉ prod dùng được (Google gọi từ ngoài vào cổng 8092 công khai); staging chỉ thử bằng curl.

**Chủ file làm một lần** (đăng nhập đúng tài khoản chủ file "Theo dõi chuyến"):

1. Mở file → *Tiện ích mở rộng → Apps Script*. `tra_tracking.gs` là script **duy nhất** của dự án (bản 13 / `Mã.gs`
   đã bỏ 05/12/2026; script tự có `onOpen` tạo menu). Dán toàn bộ `apps_script/tra_tracking.gs` vào file
   `tra_tracking` (chưa có thì *+* cạnh *Tệp* → *Tập lệnh*) → Lưu. Không thêm file khác có `onOpen`.
2. (bỏ – trước đây phải thêm `khomyTra_themMenu()` vào onOpen của bản 13.)
3. Quay lại Sheet, tải lại trang → menu **Kho Mỹ** hiện ra.
4. **Kho Mỹ → Cài đặt**:
   - Lần đầu Google hỏi cấp quyền: chọn tài khoản chủ file → "Google chưa xác minh ứng dụng này" →
     *Nâng cao* → *Đi tới … (không an toàn)* → *Cho phép* (script tự viết, chỉ gọi tới VPS khomy).
     Cấp xong chạy lại *Cài đặt*.
   - Nhập URL `http://103.163.219.238:8092` rồi API key prod.
   - Script lưu URL + key vào User Properties của chủ file (người sửa khác không đọc được), tạo tab "Tra" nếu chưa
     có, cài trigger `khomyTra_khiSua` (chỉ xóa/cài trigger của chính nó) và gọi thử API.
   - Kiểm tra trigger: Apps Script → *Trình kích hoạt* (đồng hồ) phải có `khomyTra_khiSua` – Từ bảng tính – Khi chỉnh sửa,
     chủ sở hữu là tài khoản chủ file.
5. **Kho Mỹ → Cài bảo vệ tab Tra**: khóa tab "Tra", chừa A2:A cho mọi người sửa (các tab khác giữ nguyên).
6. Dán thử vài mã vào A2… → B→K tự hiện sau vài giây.

Dán mã: nên dán bằng **Ctrl+Shift+V** (chỉ dán giá trị) để mã toàn số không bị đổi thành dạng 9.4E+21.

**Kiểm tra bằng tài khoản khác** (một gmail có quyền sửa file):

1. Mở file → không thấy menu "Kho Mỹ".
2. Dán mã vào cột A tab Tra → kết quả tự hiện ở B→K (script chạy bằng quyền chủ file).
3. Thử gõ vào ô cột B hoặc dòng 1 → bị chặn ("Bạn đang cố gắng chỉnh sửa một dải ô được bảo vệ").
4. Xóa một mã ở cột A → B→K dòng đó tự xóa.
5. Các tab khác vẫn sửa được như cũ.

Lưu ý: người có quyền sửa file vẫn mở được Apps Script và sửa code (code chạy bằng quyền chủ file). Đã chấp nhận
rủi ro này; nếu nghi lộ key thì đổi key như trên.

## Thêm / đổi / tắt nguồn

Làm trên trang **Nguồn**, không cần sửa code:
- **Kho đổi sang file mới** (vd. sang năm): *Thay file mới* → dán link → *Kiểm tra link* → *Thay file*.
  Nguồn cũ ngừng đọc nhưng dữ liệu cũ và lịch sử vẫn giữ, vẫn tìm được. Nhớ chia sẻ file mới cho tài khoản
  đọc (fastmuaho hoặc email bot) trước.
- **Kho mới**: *Thêm nguồn mới* → dán link, chọn kiểu (JEN/HANA/NONAME/VN) và tài khoản.
- Dữ liệu file mới có sau lần đọc kế tiếp (5h/6h/8h/9h/11h) hoặc bấm *Chạy ngay* ở Tổng quan.

## Dựng lại từ đầu (đổi VPS)

1. Cài Postgres, Python 3.10+.
2. `sudo -u postgres psql -c "CREATE ROLE khomy LOGIN PASSWORD '...';"` rồi
   `sudo -u postgres psql -c "CREATE DATABASE khomy OWNER khomy;"`
3. Đặt khóa Google vào `/opt/khomy/secrets/google.json`.
4. Làm theo mục "Cài đặt trên VPS".
