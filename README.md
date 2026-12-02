# khomy – Đối chiếu tracking kho Mỹ (phần chạy trên VPS)

Hệ thống kéo dữ liệu từ các file Google Sheet của kho (Jen, Hana, noname, hàng về VN), lưu vào Postgres,
xử lý đối chiếu và gửi kết quả về Google Sheet "Theo dõi chuyến".

**Trạng thái hiện tại: Bước 1 – kéo nguyên văn dữ liệu lên VPS lúc 9:00 và 11:00 mỗi ngày, lưu lịch sử dòng kho xóa, có giao diện web.**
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
  khomy/web.py         giao diện web: python -m khomy.web
  khomy/static/        trang giao diện
  sql/001_schema.sql   tạo bảng + 4 nguồn (chạy lại nhiều lần không sao)
  sql/002_tai_khoan.sql  thêm cột chọn tài khoản đọc cho từng nguồn
  sql/003_lich_su_va_nguon.sql  lịch sử dòng bị xóa + quản lý link nguồn
  sql/kiem_tra.sql     câu lệnh kiểm tra nhanh
  tools/cap_quyen.py   cấp quyền đọc bằng tài khoản cá nhân (chạy 1 lần trên Windows)
  deploy/              file systemd (đọc 9h/11h, web)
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

## Cài đặt trên VPS (bản staging)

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
for f in sql/001_schema.sql sql/002_tai_khoan.sql sql/003_lich_su_va_nguon.sql; do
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

### Bật chạy tự động lúc 9:00 và 11:00

```bash
cp deploy/khomy-ingest@.service deploy/khomy-ingest@.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now khomy-ingest@staging.timer

# xem lịch và nhật ký
systemctl list-timers | grep khomy
journalctl -u khomy-ingest@staging -n 50 --no-pager
```

Tắt: `systemctl disable --now khomy-ingest@staging.timer`

Bản prod sau này làm y hệt với thư mục `/opt/khomy/prod` và `khomy-ingest@prod.timer`
(chỉ bật **một** trong hai bản kéo dữ liệu vào cùng một database).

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

## Giao diện web

Chạy nền trên VPS, chỉ nghe `127.0.0.1` (không mở cổng ra internet), có mật khẩu (`KHOMY_WEB_USER`,
`KHOMY_WEB_PASSWORD` trong `.env`).

```bash
cp deploy/khomy-web@.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now khomy-web@staging
```

Mở từ máy Windows: chạy trong PowerShell (để cửa sổ mở)
`ssh -N -L 8091:127.0.0.1:8091 root@103.163.219.238` rồi vào trình duyệt **http://localhost:8091**.

Các trang:
- **Tổng quan**: mỗi nguồn bao nhiêu dòng, đọc lúc nào, nội dung đổi lúc nào, lỗi lần gần nhất, nút *Chạy ngay*.
- **Tìm mã**: tìm một mã trong tất cả file, cả những dòng kho đã xóa.
- **Dữ liệu**: xem nguyên văn từng tab, có lọc và phân trang.
- **Dòng đã xóa**: lọc theo nguồn, chỉ mã mất hẳn, tìm mã.
- **Nguồn**: thêm nguồn, đổi tài khoản đọc, tắt/bật, **Thay file mới**.
- **Nhật ký**: các lần đọc, chi tiết từng tab.

## Thêm / đổi / tắt nguồn

Làm trên trang **Nguồn**, không cần sửa code:
- **Kho đổi sang file mới** (vd. sang năm): *Thay file mới* → dán link → *Kiểm tra link* → *Thay file*.
  Nguồn cũ ngừng đọc nhưng dữ liệu cũ và lịch sử vẫn giữ, vẫn tìm được. Nhớ chia sẻ file mới cho tài khoản
  đọc (fastmuaho hoặc email bot) trước.
- **Kho mới**: *Thêm nguồn mới* → dán link, chọn kiểu (JEN/HANA/NONAME/VN) và tài khoản.
- Dữ liệu file mới có sau lần đọc kế tiếp (9h/11h) hoặc bấm *Chạy ngay* ở Tổng quan.

## Dựng lại từ đầu (đổi VPS)

1. Cài Postgres, Python 3.10+.
2. `sudo -u postgres psql -c "CREATE ROLE khomy LOGIN PASSWORD '...';"` rồi
   `sudo -u postgres psql -c "CREATE DATABASE khomy OWNER khomy;"`
3. Đặt khóa Google vào `/opt/khomy/secrets/google.json`.
4. Làm theo mục "Cài đặt trên VPS".
