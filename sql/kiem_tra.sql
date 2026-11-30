-- Kiểm tra nhanh sau khi kéo dữ liệu
-- 1) Mỗi nguồn: số tab, số dòng, lúc nội dung thay đổi / lúc đọc gần nhất
SELECT * FROM v_tong_quan_nguon;

-- 2) 10 lần chạy gần nhất
SELECT id, bat_dau, ket_thuc - bat_dau AS thoi_gian, trang_thai, left(ghi_chu, 200) AS ghi_chu
FROM lan_chay ORDER BY id DESC LIMIT 10;

-- 3) Chi tiết từng tab của lần chạy gần nhất
SELECT n.ten, t.tab, t.so_dong, t.ket_qua
FROM lan_chay_tab t JOIN nguon n ON n.id = t.nguon_id
WHERE t.lan_chay_id = (SELECT max(id) FROM lan_chay)
ORDER BY n.id, t.tab;
