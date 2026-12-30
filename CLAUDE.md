# khomy – ghi chú cho Claude Code

Người dùng: Tran Dat (vận chuyển hàng Mỹ → VN). Trả lời tiếng Việt, ngắn gọn.

**Quy tắc làm việc:** đưa kế hoạch cụ thể (các bước, cần chuẩn bị gì) để người dùng chốt rồi mới viết code; làm từng bước; nghe hết yêu cầu rồi mới xử lý. Tiết kiệm token, không chạy agent ngầm.

**Quyền tự làm (từ 05/12/2026):** Claude tự commit, `git push origin dev`, ssh deploy staging và test – không cần hỏi.
**Deploy prod** (`git push origin dev:main` + `deploy.sh prod`): Claude được tự làm KHI staging đã test đạt
(chạy xử lý không lỗi, so sánh Tra cũ/mới chỉ khác đúng phần đang sửa). Có khác biệt ngoài dự kiến → dừng, hỏi người dùng.
**Bắt buộc trước deploy prod:** gọi thật `/api/tra` trên staging qua HTTP (curl `http://127.0.0.1:8091/api/tra?ma=…` + POST, header
X-API-Key) với vài mã thật, GỒM mã tách (vd 1z65a5644211823931, 23931-2, 662210-3), mã gộp (12001), mã về VN (876081505679);
chỉ deploy khi trả 200. Sau deploy prod gọi lại trên 8092. (Bài học 05/12: gọi tra() trong Python không bắt lỗi JSON → prod 500.)
**Không bao giờ đụng soibds** (thư mục, DB, service, cấu hình của soibds trên VPS).

## Hệ thống

Đọc các Google Sheet kho Mỹ → Postgres trên VPS → xử lý đối chiếu → web xem kết quả.

- VPS: `root@103.163.219.238` (dùng chung với soibds nhưng tách riêng: role `khomy`, DB `khomy` + `khomy_staging`, thư mục `/opt/khomy/{staging,prod}`, secrets `/opt/khomy/secrets` chmod 600). Không đụng gì của soibds.
- Repo private GitHub `cbzdlg173/khomy`; bản trên Windows `C:\Users\ADMIN\khomy`.
- **Không đẩy** `.env`, file `.json` (khóa bot, `client_secret.json`, `fastmuaho_token.json`) hay dữ liệu khách lên GitHub. Dữ liệu xuất để thử đặt ở `C:\Users\ADMIN\khomy_data` (ngoài repo).

## Nguồn

Bảng `nguon`, quản lý ở trang web **Nguồn** (không sửa code).

| Kiểu   | File                          | Tài khoản đọc |
|--------|-------------------------------|---------------|
| JEN    | VMC 9/2026 (file gốc kho Jen) | user = fastmuaho@gmail.com (OAuth, token `/opt/khomy/secrets/fastmuaho_token.json`) |
| NONAME | NONAME 2026 (chỉ dùng tab VN) | fastmuaho |
| HANA   | 7939 (file "Kho Hana 7939")   | bot = crawler-bot@crawl-real-estate.iam.gserviceaccount.com |
| VN     | Hàng về VN                    | bot |

Kho đổi file mới: trang Nguồn → **Thay file mới** (nguồn cũ lưu trữ, giữ dữ liệu).

## Hai bản

| | prod | staging |
|---|---|---|
| Thư mục / nhánh | `/opt/khomy/prod`, `main` | `/opt/khomy/staging`, `dev` |
| DB | `khomy` | `khomy_staging` |
| Web | `khomy-web@prod`, công khai http://103.163.219.238:8092 (`KHOMY_WEB_HOST=0.0.0.0`) | `khomy-web@staging`, 8091, chỉ qua tunnel (`KHOMY_WEB_HOST=127.0.0.1`) |
| Timer 5h/6h/8h/9h/11h | `khomy-ingest@prod.timer` | không có (Chạy ngay chỉ ghi vào khomy_staging) |

- Quy trình: sửa trên `dev` → `bash /opt/khomy/staging/deploy/deploy.sh staging` thử → merge vào `main` (`git push origin dev:main`) → `bash /opt/khomy/prod/deploy/deploy.sh prod`.
- `deploy/deploy.sh <staging|prod>`: pull đúng nhánh, pip install, chạy `sql/NNN_*.sql`, restart web; prod chạy thêm `khomy.xu_ly`. Dừng nếu `.env` trỏ sai DB.
- `deploy/sao_chep_du_lieu.sh`: chép prod → staging (chỉ xóa/tạo lại đúng `khomy_staging`, pg_dump --no-owner --no-acl, nạp bằng role khomy).
- Mở web: prod http://103.163.219.238:8092 (công khai, Basic auth); staging qua tunnel `ssh -N -L 8091:127.0.0.1:8091 root@103.163.219.238` → http://localhost:8091.

## Luồng chạy

- `python -m khomy.ingest` (systemd timer `khomy-ingest@prod`, 5:00, 6:00, 8:00, 9:00, 11:00 giờ VN): đọc mọi tab, tab không đổi (md5) thì bỏ qua; lưu `raw_dong` (+ `lan_dau_thay`), dòng kho xóa vào `dong_da_xoa` (+ `con_o_tab`); cuối cùng gọi `xu_ly.chay()`.
- `python -m khomy.xu_ly`: bước 2, mọi nguồn JEN đang bật → bảng `ket_qua` (+ `ket_qua_tong`).
- `python -m khomy.web` (systemd `khomy-web@<ban>`, địa chỉ `KHOMY_WEB_HOST` (mặc định 127.0.0.1), cổng `KHOMY_WEB_PORT`, Basic auth từ `.env`).
- SQL migration chạy theo thứ tự `sql/001…004` (chạy lại không sao). Trên VPS lấy chuỗi kết nối:
  ```sh
  U=$(grep '^KHOMY_DATABASE_URL' .env | cut -d= -f2- | tr -d '"'); psql "$U" -f sql/00x_….sql
  ```
  (mật khẩu DB có `@` nên `.env` dùng dạng `host=… password=…`).

## Bước 2 – quy luật xử lý file Jen (`khomy/xu_ly_jen.py`, chốt 04/12/2026)

- **Tab kho** (1038, 16027, 4914, 5322+5339, 7939, GIANG): khối 3 cột = ngày về kho, tracking, tracking đổi. Ô tracking trống mà cột 3 có mã → lấy cột 3. Một tracking ở 2 tab kho → giữ 2 dòng.
- **Tracking đổi** → thêm dòng ngay dưới, Note "Tracking đổi của …", cùng thông tin chuyến.
- **REPACK1** (repack2 hiện không có người làm, cột để trống): `[giờ, mã, loại hàng]`.
  - Gộp: dòng mã 4–5 số (vd 9001, 10038, 12002) LUÔN mở kiện gộp mới, có hay không loại hàng (kho hay quên điền);
    mã 3/6 số chỉ mở khi có loại hàng (mã 6 số là đuôi tracking, vd 385245). Con = các dòng ngay sau để trống
    loại hàng, dừng ở dòng có loại hàng hoặc mã 4–5 số khác (chốt 05/12).
  - Tách: `<đuôi>-n` (vd 79477-1) sau dòng repack của tracking gốc; mỗi kiện một dòng.
    Số kiện = số mã `-n` trong REPACK (chốt 05/12). Kiện chưa có trong tab chuyến nào → dòng của tracking gốc,
    Note "Tách", Chuyến "Chưa xếp chuyến", track đóng chuyến = mã kiện, repack 1 = giờ repack kiện (vào bảng chưa đóng).
    Tra: mã gốc → "tách 3 kiện – còn 1 kiện chưa xếp (662209-3)"; mã kiện → "kiện 3/3 của <gốc>".
    Mã gốc có trên tab chuyến (kho để nguyên nhãn gốc cho 1 kiện) → lấp kiện thiếu số nhỏ nhất: chuyến/thùng/ngày đóng
    theo dòng mã gốc, Note "Tách, đi bằng nhãn tracking gốc" (`NHAN_GOC`). Mã gốc có trong file Hàng về VN → cũng tính 1 kiện
    (lấp kiện thiếu nhỏ nhất, hoặc cho kiện đã lấp nhãn gốc) – `ve_vn.kien_tach`, dùng cho Tra + danh sách chưa xếp (chốt 05/12).
    Tracking gốc tìm ở kho Jen → tab SCAN file 7939 → noname (`xu_ly.TAB_NONAME`), đuôi chỉ nhận khi duy nhất; thấy thì gắn
    mọi kiện vào gốc đó. Không thấy: kiện đã lên chuyến = "Không scan", kiện chưa lên = dòng riêng không tracking,
    Note "Tách, không có tracking gốc trong kho" (Tra: "kiện 3/5, không có tracking gốc trong kho"; vd 662210-3).
- **Tab chuyến** = tab có dòng V1, V2… (mở thùng). Giữ nguyên tên tab (51, V58(59)…). Dòng trống giờ → lấy giờ dòng trên, tô tím ô Ngày đóng. Bỏ dòng ghi chú cắt chuyến ("37KIEN 579.7KG", "18.35KG CIGAR"…).
- **Khớp:** đúng mã (cả dạng 420+ZIP; mã vạch FedEx 34 số bắt đầu 96/10/11/12/13 thêm khóa 12 số cuối, tra 12 số vẫn hiện mã 34 số ở Note – `cac_khoa`, dùng chung mọi nơi) → wm ngắn X76288 ↔ x76288E6952 (Note "wm") → đuôi số (mã ≤10 ký tự khớp đủ độ dài; mã dài phải trùng 10 số cuối; duy nhất, ngày về kho ≤ ngày đóng).
- Không thấy trong kho Jen → tìm ở tab **SCAN** của file 7939 (Kho "7939 · Giao Tri", NgayVeKho = SCAN DAILY sớm nhất, Note "7939 chuyển sang <ngày Scan Giao Tri>", tô xanh dương). Tab kho "7939" của file Jen giữ tên "7939". Vẫn không thấy → "Không scan".
- **Khớp đuôi vét** (`khomy/vet_duoi.py`, chốt 05/12/2026; chạy cuối cùng trong `xu_ly.chay`, riêng từng file Jen / 7939):
  A = dòng "Không scan", B = hàng "Chưa xếp chuyến" (bỏ kiện tách, "Tracking đổi của", Kho "7939 → Jen"); n = 10→5,
  đuôi n trùng + DUY NHẤT cả hai phía, ngày đóng ≥ ngày về kho − 1 ngày; ghép xong bỏ cả hai rồi xét n kế. Dòng B lấy
  chuyến/ngày đóng/track đóng/thùng của A, Note "khớp đuôi N số", mau `duoi_vet` (vàng, lọc "Khớp đuôi vét" ở trang Xử lý).
  Thống kê ở `ket_qua_tong.thong_ke.vet_duoi` / `vet_duoi_cap`.
- Kho có mà chưa lên chuyến → Chuyến "Chưa xếp chuyến" (cam). noname = ngày (không giờ) ở tab VN.
- **Thứ tự dòng:** theo NgayVeKho, "Không scan" cuối. Mỗi file Jen xử lý riêng (V46–V49 nhiều "Không scan" vì hàng scan trước 15/09 nằm ở file tháng trước).
- **Mẫu chuẩn:** Google Sheet "mẫu" `1hsNMnega2Gn9asg9K1gft4IoqyY2bwfilALGsDjjBWw` (5 dòng lệch đã giải thích là lỗi mẫu).
- Lần chạy 04/12: 8.304 dòng, chưa xếp 231, không scan 1.386, Hana 124 mã.

## Bước 2b – file 7939 (`khomy/xu_ly_7939.py`, chốt 05/12/2026; chi tiết README)

- Chạy sau Jen, ghi `ket_qua`. Bỏ tab REPACK/NONAME/DANH SÁCH FILE. Tab SCAN: khối 4 cột, mỗi lượt SCAN DAILY một dòng,
  Kho "7939 · <tab>"; Giao Tri chỉ là Note "Giao Tri 30/11" (mã chỉ có ở Giao Tri → dòng "7939 · Scan Giao Tri").
- Tab chuyến theo tiêu đề, "Thùng N" mở thùng, Trackings phụ (tab SCAN và tab chuyến) = tracking đổi.
- Ô có khoảng trắng + chữ = ghi chú (bỏ phần trong ngoặc trước khi xét); mã `spG…` là mã (chỉ 7939).
- Thiếu ngày lấy dòng trên (mau `ngay_tren` tô ô NgayVeKho / `gio_tren` ô Ngày đóng); chỉ có giờ → ghép ngày dòng trên.
- Chuyến: tab chuyến 7939 → chuyến Jen (Note "chuyến Jen") → "Đã giao Jen 30/11" + Kho "7939 → Jen" (Jen chưa scan;
  vẫn vào bảng chưa đóng, tồn từ ngày giao = cột ngày đóng) / "Đã giao Jen" + "Jen đã scan, chưa xếp" → "Chưa xếp chuyến".
- Lần chạy 05/12 (staging): 4.796 lượt, 4.310 dòng hàng, lên chuyến 7939 3.410, chuyến Jen 510, giao Jen 86, chưa xếp 315 dòng, không scan 49.

## Sửa 30/12/2026 – 7939 ↔ Trí, khớp VN (`docs/yeu-cau-7939-tri-va-khop-vn.md`, test `tests/`)

- Trí = Jen; hiển thị "Trí" (Kho "7939 → Trí", "Đã giao Trí", "chuyến Trí"). Tên kho 1038, 16027… giữ nguyên.
- Hàng 7939 chưa đóng (Note tab Tra + tab Chưa xếp): "Còn ở 7939" / "Đã giao Trí 28/12 chiều – Trí chưa scan" /
  "Trí đã scan" (+ "7939 không ghi giao"); chỉ có ở Scan Giao Tri: "7939 không scan nhận". G3:G5 tab Chưa xếp = 3 số đếm.
- Ngày giao = mốc cột F Scan Giao Tri ("139 track drop ngay 28/12/26 AM"), áp ngược tới sau mốc trước; mốc đầu chỉ N dòng
  cuối ("không rõ ngày giao"), sau mốc cuối "chưa ghi ngày chở". Kiểm thùng cột D -> `thong_ke.kiem_thung`.
- Tab chuyến 7939: ô Trackings là ghi chú mà Trackings phụ có mã -> lấy mã phụ (vd tab H9).
- Mã 6–7 số Trí scan (618445, 9886262) -> mã đủ trong file 7939 (ưu tiên cùng tracking phụ; Note "Trí scan 618445", Tra mã 6 số vẫn ra).
- wm: `xj.wm_goc` (hoa thường, ký tự lạ, dạng đảo E1090E43912); `chuan` bỏ ký tự lạ cuối. Vét đuôi tối thiểu 6 số, mã lặp
  ở 2 tab chuyến (V73/V73-3) tính 1, Note "khớp đuôi N số, mã đủ: …".
- File VN (`ve_vn.tim_chi_tiet`): đúng mã -> wm -> đuôi 2 chiều ≥6 (duy nhất cả hai phía, mã VN lặp tính 1; 6–7 số cần
  ngày VN sau ngày scan; bỏ mã chỉ 420+ZIP); Tra dò thêm mã track đóng chuyến. Ngày trống/tương lai: "ngày VN lỗi".
  Chuyến "V73 - 7121 -3-2" -> "V73". Lệch 1–2 ký tự: chỉ Note "nghi trùng: …" (`khomy/nghi_trung.py`).
  Mã ngắn 7–9 ký tự lệch đúng 1 ký tự với đuôi mã dài (4111453 ↔ 34411453) cũng chỉ "nghi trùng".
- up_web: dòng có chuyến mà cột tracking chỉ là đuôi số (khớp đuôi / vét đuôi) -> up thêm track_dong (mã đủ).
  up_web chỉ đọc ket_qua, không đọc file VN: đổi sang "Đã về VN" không làm up lại. Prod chưa bật up_web (30/12).

## Bước 3 – Tổng quan (`khomy/tong_quan.py`, chốt 05/12/2026)

- Đọc thẳng `raw_dong` của nguồn đang bật (không bảng mới), nhớ tạm trong web theo `raw_tab` (max cap_nhat_luc, số tab, số dòng).
- Thẻ mỗi nguồn: ngày mới nhất = ngày scan lớn nhất trong sheet; "ngày trước đó" = ngày có dữ liệu liền trước; N tracking = số mã khác nhau; bảng hiện đủ dòng (mã trùng 2 sheet vẫn 2 dòng). Ngày > hôm nay+1 bỏ qua.
- 7939 (Hana): tab có SCAN, khối 4 cột. Jen: tab kho, khối 3 cột (tracking phụ = tracking đổi). NONAME: tab VN. Hàng về VN: thẻ đơn giản.
- Bảng chưa đóng chuyến: `ket_qua` (Jen + 7939) chuyến "Chưa xếp chuyến" hoặc Kho "7939 → Jen", bỏ "Tracking đổi của…", có cột Nguồn, tồn lâu nhất lên đầu.
  Mã đã về VN (`ve_vn`) tách sang bảng riêng "Đã về VN nhưng kho chưa scan chuyến" (`/api/tong-quan/ve-vn-chua-scan[?tai=1]`).
- API: `/api/tong-quan`, `/api/tong-quan/scan?nguon_id=&ngay=YYYY-MM-DD[&tai=1]`, `/api/tong-quan/chua-dong[?tai=1]`.

## Tab "Chưa xếp chuyến" của Sheet Theo dõi chuyến (`khomy/ghi_chua_xep.py`, chốt 05/12/2026)

- Ghi sau mỗi lần `khomy.ingest` (timer + Chạy ngay), bằng bot (quyền ghi `spreadsheets`); chạy tay `python -m khomy.ghi_chua_xep`.
  Bật bằng `.env`: `KHOMY_CHUA_XEP_SHEET` (id file) + `KHOMY_CHUA_XEP_TAB` (nháy kép). prod: file thật, tab "Chưa xếp chuyến"; staging: file riêng "Theo dõi chuyến (test)" `1wJscG-lAacxS7jgCoywb8BXIhPEf2-E1kJFBa_b6d3Y` (KHÔNG ghi file thật).
- Dữ liệu = `tong_quan.chua_dong()[0]` (cùng bảng Tổng quan, bỏ đã về VN), sắp ngày về kho cũ nhất lên đầu; xóa A2:E + G:I rồi ghi lại, không đụng dòng 1.
  Note: "tồn N ngày", note bước 2; Kho "7939 → Jen" chỉ "7939 đã giao Jen 30/11 – Jen chưa scan" + "tồn N ngày" (Tra cũng vậy, bỏ
  "Đang ở kho 7939"). C tô >30 ngày đỏ nhạt, 8–30 cam nhạt. Chỉ G1 tổng, G2 giờ cập nhật (bảng tóm tắt G4 bỏ; G:I xóa sạch mỗi lần).
  Khóa tab (mô tả "khomy: tab chưa xếp chuyến…", editors = bot; chủ file luôn sửa được). Lỗi → chỉ nối vào `lan_chay.ghi_chu`.

## Bước 4 – API tra + tab "Tra" (`khomy/tra.py`, `apps_script/tra_tracking.gs`, chốt 05/12/2026)

- `GET/POST /api/tra` (≤2000 mã), header `X-API-Key`, key ở `KHOMY_API_KEYS` (.env; staging và prod khác key). Không hỏi mật khẩu web.
- Tra: `ket_qua` mọi file Jen (cả lưu trữ, ưu tiên `them_luc` mới) → `ket_qua` file 7939 có chuyến 7939
  ("Đã lên chuyến 7939 H8 (30/11/26)" / "7939 <tên tab>", cũng thay cho "Chưa xếp chuyến" của Jen; mỗi dòng chuyến hiện 1 lần) → dòng 7939 chưa lên chuyến ("Đang ở kho 7939 (scan …)") → `dong_da_xoa` (xóa khỏi tab chuyến 7939 vẫn = đã lên chuyến 7939).
  → cuối cùng NONAME tab VN, MY, AMAZON CASE, RETURN SENDER, HOLD (`TAB_NONAME`; cột B, C, chỉ khớp đúng mã cac_khoa, không đuôi/wm; tab mới phải kiểm bố cục rồi thêm tay)
  → "Ở noname", Note "NONAME 2026 – tab RETURN SENDER dòng 12" (`raw_dong.dong` = số dòng thật trên sheet).
  → sau cùng **Đã về VN** (ưu tiên cao nhất, `khomy/ve_vn.py`): mã tra / tracking / tracking đổi của dòng tìm được có trong file
  "Hàng về VN" (Sheet1: A ngày yyyy-mm-dd, C chuyến "V65+H6- 7121", D TRACKING; chỉ dữ liệu 2026; khớp cac_khoa, không đuôi;
  ngày trống/sai dạng → ngày sớm nhất cùng chuyến; nhiều lượt → mới nhất). Note "về VN 26/11/2026 – V65+H6"
  (+ "kho chưa scan chuyến" nếu trước đó Chưa xếp / Không tìm thấy / Ở noname); loai cũ giữ ở `loai_kho`.
  Từng kiện tách xét riêng theo mã kiện (track_dong): kiện đã về VN không tính chưa xếp, không ghi "tồn", không vào danh sách
  chưa xếp / tab Chưa xếp chuyến; mã gốc = "Đã về VN" khi mọi kiện về VN. Kiện scan trùng + kiện cùng gốc không scan →
  Note "23931-1 scan 2 lần, 23931-2 không scan – có thể kho scan nhầm" (chốt 05/12/2026).
- `loai`: ve_vn / da_dong / tach / chua_xep / hana / khong_scan / noname / khong_thay. Chỉ mục nhớ trong web, dựng lại khi `ket_qua_tong.luc`/raw 7939/raw NONAME đổi.
- Apps Script `tra_tracking.gs` là script DUY NHẤT trong dự án của Sheet "Theo dõi chuyến" (`1z5Sd3JWC5Pks5OnTyX_ZVvJPUvGlmKcGhvXPaLgvxts`;
  bản 13 / Mã.gs bỏ 05/12/2026): tự có `onOpen` (menu Kho Mỹ), không onEdit đơn giản, tên khác tiền tố `khomyTra_`.
  Trigger installable `khomyTra_khiSua` do chủ file cài; URL + key ở User Properties chủ file; chỉ khóa tab "Tra" (chừa A2:A).
  Tab Tra (chốt 05/12): A Mã tra | B Trạng thái (chỉ Đã về VN (xanh đậm) / Đã đóng / Chưa xếp / Ở noname (tím) / Không tìm thấy) | C Note (mọi chi tiết, mã cặp) |
  D NgayVeKho | E Kho | F Chuyến | G Ngày đóng | H track đóng chuyến | I repack 1 | J Thùng | K Cập nhật lúc (cột noname bỏ). API tính sẵn ở `hien_thi`.
  Hướng dẫn: README mục "API tra tracking".
