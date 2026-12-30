# Yêu cầu 30/12/2026: 7939 → Trí, trạng thái hàng 7939, khớp mã VN

(Chép nguyên văn yêu cầu của người dùng.)

BƯỚC 0. Tôi đang ngồi máy Windows, trước đó làm trên Mac. Chạy git status,
git fetch, chuyển sang nhánh dev và git pull --ff-only. Nếu máy này có thay đổi
chưa commit hoặc bị lệch nhánh thì dừng lại báo tôi, không tự xóa/ghi đè.
Lưu toàn bộ yêu cầu này vào docs/yeu-cau-7939-tri-va-khop-vn.md rồi làm.
Chỉ làm trên staging, không ghi vào tab thật của Sheet, không đụng soibds.

## A. TÊN GỌI
Trí và Jen là một. Chỗ nào hiển thị cho người dùng thì ghi "Trí"
(Kho "7939 → Trí"). Tên kho 1038, 16027, 5322+5339, GIANG giữ nguyên.

## B. TRẠNG THÁI HÀNG 7939
- Còn ở 7939: có trong SCAN DAILY, chưa có ở Scan Giao Tri, tab 7939 trong
  file VMC của Trí, tab H hay chuyến nào.
- Đã giao Trí – Trí chưa scan: có ở Scan Giao Tri, chưa có trong file của Trí.
- Đã giao Trí – Trí đã scan: có trong tab 7939 của Trí, chưa đóng chuyến.
- Đã đóng chuyến / Đã về VN: như cũ, ưu tiên cao hơn. Tab H của 7939 cũng
  là đóng chuyến.

Khớp cả Trackings và Trackings phụ. Trí scan mà Scan Giao Tri không có: vẫn là
"Trí đã scan", Note "7939 không ghi giao". Có Scan Giao Tri mà không có
SCAN DAILY: Note "7939 không scan nhận".
Ghi trạng thái vào Note của tab Chưa xếp chuyến và tab Tra, giữ nguyên thứ tự
cột. G3:G5 tab Chưa xếp chuyến ghi 3 số đếm: Còn ở 7939 / Trí chưa scan /
Trí đã scan.

Ngày giao: giờ ở Scan Giao Tri là giờ NHẬN chép từ SCAN DAILY, không dùng.
Lấy từ cột F, vd "139 track drop ngay 28/12/26 AM": nằm ở mã cuối chuyến chở,
áp dụng ngược lên tới sau mốc trước. Mốc đầu (dòng 600) chỉ áp dụng 105 dòng
cuối, các dòng cũ hơn ghi "không rõ ngày giao". Dòng sau mốc cuối ghi
"chưa ghi ngày chở". Ví dụ Note: "Đã giao Trí 28/12 chiều – Trí chưa scan".

Kiểm thùng: cột D (dòng cuối thùng) là số tracking của thùng. Đếm khác số ghi
thì báo dòng, giờ, số ghi, số đếm, và mã SCAN DAILY sát giờ đó mà không có
trong Scan Giao Tri.

## C. KHỚP MÃ
1. Tìm nguyên nhân các mã ở mục D vẫn "Chưa xếp chuyến" trước khi sửa.
2. Walmart: X12345 khớp X12345E678, không phân biệt hoa thường, bỏ ký tự lạ ở
   cuối. Nhận cả dạng đảo E1090E43912.
3. Khớp đuôi 2 chiều, tối thiểu 6 số. Dòng VN lặp cùng mã chỉ tính là 1 khi
   xét "duy nhất".
4. Đuôi 6-7 số: chỉ tự khớp khi duy nhất và ngày về VN sau ngày scan.
   Note "khớp đuôi, mã đủ: ...".
5. Mã 6 số Trí scan phải nối với mã đủ trong Scan Giao Tri / SCAN DAILY,
   ưu tiên khi cùng tracking phụ. (Sửa 30/12: cả mã 7 số, vd 9886262, nếu duy nhất.)
6. Dòng VN trống ngày hoặc ngày tương lai: vẫn khớp, Note "ngày VN lỗi".
7. Lệch 1-2 ký tự: không tự khớp, chỉ Note "nghi trùng: ...".

## D. MÃ KIỂM THỬ (dữ liệu sáng 30/12/2026), viết thành test
- 618445 = 1Z1Y403EYW10618445, về VN V73
- 971978 = 1Z882677YW67971978, về VN V74
- 318138 = 1Z300F390300318138
- 889751 = 1Z65A5640371889751, về VN V73
- 906222 = 1195266471070009723600537524906222, về VN V73
- E14090, R60582, Y85575, S03698, E43912, Q86225: Đã về VN
- 1Z1BE584YW51171399: Đã về VN V62
- 4209720678549400150105794105422083: Đã về VN V55
- 42097206785400800260146339105812: Đã về VN V73
- 1001910570160009720600860011609330: Đã đóng chuyến (tab H9)
- 1LSCXO507029170: chỉ báo nghi trùng 1NSCX0507029170
- TBA336809528222: chỉ báo nghi trùng tba337009528222
- 030972069234690340106807844275: Đã giao Trí 28/12 chiều – Trí chưa scan
- 4209720678549205590333348434020708: Đã giao Trí 28/12 sáng – Trí chưa scan
- ~~C12215229886262: Đã giao Trí 17/12 sáng – Trí chưa scan~~ (ghi sai, sửa 30/12: Trí scan 9886262 là 7 số
  cuối của mã này, duy nhất thì nối lại -> Trí đã scan / trạng thái sau đó; 886262 đã đóng V74, về VN V74)
- Thùng 22/12 (dòng 1736 Scan Giao Tri): ghi 26, đếm 25, nghi sót
  9621091390007438759400386545706629

## E. XONG THÌ BÁO
- Mã nào rời "Chưa xếp chuyến", khớp với mã nào, theo luật nào.
- 3 số đếm của 7939 và danh sách "Trí chưa scan".
- Tự làm trọn: test, commit, push nhánh dev, deploy staging.
  DỪNG ở staging, chờ tôi duyệt mới lên prod.
