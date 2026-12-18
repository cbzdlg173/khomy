# Trạng thái dự án khomy – đối chiếu tracking kho Mỹ
 
Cập nhật: 18/12/2026. Thay cho `ke-hoach-chuyen-len-vps.md` (bản 30/11, đã cũ).
 
## 1. Mục tiêu
Với mỗi tracking, biết hàng đang ở đâu: scan vào kho Mỹ → repack → đóng chuyến → noname → **Đã về VN**.
Mọi xử lý chạy trên VPS; Google Sheet "Theo dõi chuyến" chỉ hiển thị và tra cứu.
 
## 2. Đang chạy (prod)
| Hạng mục | Trạng thái |
|---|---|
| Đọc nguồn tự động 5h, 6h, 8h, 9h, 11h (giờ VN) | ✅ |
| Xử lý file Jen (VMC theo tháng) | ✅ |
| Xử lý kho 7939 (tên cũ Hana), bỏ tab REPACK, NONAME, DANH SÁCH FILE | ✅ |
| noname (tab VN, khớp đúng mã) | ✅ |
| Hàng về VN → trạng thái "Đã về VN" (ưu tiên cao nhất) | ✅ (nguồn VN còn thiếu chút dữ liệu) |
| API `/api/tra` có khóa `X-API-Key` | ✅ |
| Tab **Tra** trong Sheet (dán mã ở cột A, ra trạng thái) | ✅ |
| Tab **Chưa xếp chuyến** (bot ghi, cũ nhất lên đầu, G1 tổng, G2 giờ cập nhật) | ✅ (~360–370 mã) |
| Bỏ Apps Script bản 13 (Mã.gs + trigger `capNhatTuDong`) | ✅ |
 
## 3. Hạ tầng
- VPS `103.163.219.238` (dùng chung với soibds, **không đụng soibds**).
- Staging: `/opt/khomy/staging`, DB `khomy_staging`, cổng 8091 (SSH tunnel). Nhánh `dev`.
- Prod: `/opt/khomy/prod`, DB `khomy`, cổng 8092. Nhánh `main`.
- Secrets: `/opt/khomy/secrets` (chmod 600). Không đẩy `.env`, file `.json`, dữ liệu khách lên GitHub.
- Deploy: `deploy/deploy.sh staging|prod`. Chỉ lên prod khi staging test pass (gồm `/api/tra`).
- Repo private `cbzdlg173/khomy`, làm qua Claude Code (Auto mode) tại `C:\Users\ADMIN\khomy`.
 
## 4. Nguồn
| Kiểu | File | Tài khoản đọc |
|---|---|---|
| JEN | VMC theo tháng (vd "VMC 9/2026") | fastmuaho (OAuth) |
| NONAME | NONAME 2026 – tab VN | fastmuaho |
| 7939 | Kho Hana 7939 | bot service account |
| VN | Hàng về VN | bot |
 
Đổi file mới: chỉ cần thay link nguồn.
 
## 5. Đầu ra trên Sheet
- **Tra**: A Mã tra | B Trạng thái | C Note | D NgayVeKho | E Kho | F Chuyến | G Ngày đóng chuyến | H track đóng chuyến | I repack 1 | J Thùng | K Cập nhật lúc.
  Trạng thái: Đã về VN · Đã đóng chuyến · Chưa xếp chuyến · Ở noname · Không tìm thấy.
  Chỉ A2:A cho người khác sửa. Menu "Kho Mỹ": Tra lại tất cả / Xóa kết quả / Làm lại tiêu đề / Cài đặt / Cài bảo vệ.
- **Chưa xếp chuyến**: Tracking | Note | Ngayvekho | Tracking đổi | Kho.
 
## 6. Quy luật khớp đã chốt
- Tracking đổi → thêm 1 dòng riêng, cùng thông tin chuyến.
- 420+ZIP; FedEx 34 số → 12 số cuối.
- wm: `X76288` ↔ `x76288E6952`.
- Khớp đuôi: mã ≤10 ký tự khớp đủ độ dài, mã dài khớp 10 số cuối; phải duy nhất.
- Gộp: mã 4–5 số mở thùng gộp. Tách: `<đuôi>-n`, mỗi kiện một dòng.
- Tab chuyến nhận bằng `V1`, `V2`…; bỏ ghi chú cắt chuyến ("37KIEN 579.7KG").
- Tab "Scan Giao Tri" của 7939 = lô gửi sang Jen.
 
## 7. Đã giao cho Claude Code – cần kiểm tra kết quả
| Việc | Ví dụ |
|---|---|
| Quét đuôi 10→5 số giữa mã "Không scan" và "Chưa xếp" | 337248 ↔ 5337248 |
| Nhãn gốc thế cho kiện tách bị thiếu | 586625 |
| Scan trùng, "Đã về VN" xét theo từng kiện | 23931 |
| Note 7939: "7939 đã giao Jen dd/mm – Jen chưa scan" | |
| Bỏ bảng tóm tắt G4 ở tab Chưa xếp chuyến | |
| FedEx 34 số đầu 10/11/12/13 → 12 số cuối, Note giữ mã đủ | |
| Staging không ghi vào tab thật của Sheet | |
| (Tùy chọn) tự tra lại tab Tra lúc 5:30, 6:30, 8:30, 9:30, 11:30 | |
 
## 8. Up dữ liệu lên web tracking công ty (đang làm, 18/12/2026)
Web `tracking.fastexpress.com.vn` (PDOCrud, sau Cloudflare). Mục tiêu: khomy tự up mã mới, mã đã up thì bỏ qua.
- **Cách up (đã test OK 18/12)**: đăng nhập (`login.php` → POST `/script/pdocrud.php` multipart: 2 trường tên base64 user/pass + `pdocrud_instance` lấy từ HTML trang login + `pdocrud_data[action]=selectform`), rồi POST `index.php` với file ở trường `file_tracking` (trả 302).
- **File .xlsx phải lưu chữ kiểu sharedStrings** (Excel/XlsxWriter). File openpyxl (inlineStr) web nhận nhưng không đọc được dòng nào.
- Mẫu: dòng 1 tiêu đề, dòng 2 trống, dữ liệu từ dòng 3, mọi ô dạng text, ngày `dd/mm/yyyy`.
  - Về kho: `Tracking | Note | NgayVeKho`
  - Đóng hàng: `Tracking | Note | NgayDongHang | Chuyen | DuKienNgayVe` (Note, DuKienNgayVe để trống)
- **Web gộp theo Tracking**: up đóng hàng cho mã đã có → cập nhật cùng dòng (không tạo dòng trùng).
- Luôn up **mã đầy đủ**, không up đuôi. Kiện tách (`<đuôi>-n`): chỉ cần 1 kiện được đóng chuyến là up mã đầy đủ với chuyến đó.
- Mốc (chốt 18/12 tối): chụp toàn bộ mã hiện có làm mốc "đã up" (cả về kho lẫn đóng chuyến). Từ đó **so chênh lệch, không lọc theo ngày**: mã chưa có trong bảng đã up → up, dù ngày scan là ngày cũ (kho scan bù). Ví dụ mốc 500 mã, mai thấy 570 → up đúng 70 mã mới. Đóng chuyến tương tự: mã mới được đóng chuyến (chưa up đóng hàng) → up. Ghi bảng đã up trong DB (tracking, loại, thời điểm, tên file).
- Đã đối chiếu thử ngày 17/12 (Claude Code xuất 167 về kho / 206 đóng chuyến V74), người dùng thấy ổn.
- **Mã nào được up**: không phân biệt kho/tab nào (Jen, 7939, repack, chuyến…). Mã lần đầu xuất hiện ở bất kỳ đâu → up file về kho, NgayVeKho = ngày xuất hiện sớm nhất (scan; không có scan thì lấy ngày repack…). Mã được đóng chuyến → up file đóng hàng, kể cả mã "Không scan". Tracking đổi cũng là một tracking → up.
- Bỏ dòng số thùng (vd `V27`).
- Chạy tự động ngay sau mỗi lần khomy đọc nguồn (đề xuất chạy trên VPS). Báo cáo: tab **"Up web"** trong Sheet Theo dõi chuyến liệt kê từng mã đã up (giờ up, loại, tracking, ngày, chuyến, file) + mã "cần xem", để người dùng đối chiếu.
- Dòng test `TESTCLAUDE181226` (về kho + V99) đang nằm trên web, cần xóa.
 
## 9. Còn mở
- Bỏ hẳn web UI, chuyển Nguồn / Chạy ngay vào menu Sheet? Chưa chốt.
- Bổ sung dữ liệu còn thiếu cho nguồn Hàng về VN.
- `CLAUDE.md` trong repo đã cũ (vẫn ghi web UI, lịch 9h/11h) → cần cập nhật theo file này.
 