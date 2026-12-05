-- Database: khomy (chạy bằng role khomy)
-- Bước 1: lưu nguyên văn dữ liệu 4 file Google Sheet + nhật ký mỗi lần kéo.

-- Danh sách nguồn (sửa ở đây thay vì sửa code)
CREATE TABLE IF NOT EXISTS nguon (
    id              serial PRIMARY KEY,
    ten             text NOT NULL UNIQUE,         -- tên hiển thị
    kieu            text NOT NULL,                -- JEN / HANA / NONAME / VN
    spreadsheet_id  text NOT NULL,
    bat             boolean NOT NULL DEFAULT true,
    tu_ngay         date,                         -- chỉ dùng ở bước xử lý (VN đọc từ ngày này)
    ghi_chu         text
);

-- Nguyên văn từng dòng của từng tab (ảnh chụp mới nhất)
CREATE TABLE IF NOT EXISTS raw_dong (
    nguon_id   int  NOT NULL REFERENCES nguon(id) ON DELETE CASCADE,
    tab        text NOT NULL,
    dong       int  NOT NULL,          -- số dòng trong tab gốc (1 = dòng đầu tiên)
    o          text[] NOT NULL,        -- các ô của dòng, đúng chữ hiển thị trên sheet
    PRIMARY KEY (nguon_id, tab, dong)
);

-- Trạng thái từng tab: dùng để bỏ qua tab không thay đổi
CREATE TABLE IF NOT EXISTS raw_tab (
    nguon_id      int  NOT NULL REFERENCES nguon(id) ON DELETE CASCADE,
    tab           text NOT NULL,
    so_dong       int  NOT NULL,
    so_cot        int  NOT NULL,
    dau_van_tay   text NOT NULL,       -- md5 nội dung tab
    cap_nhat_luc  timestamptz NOT NULL DEFAULT now(),   -- lần cuối nội dung thay đổi
    kiem_tra_luc  timestamptz NOT NULL DEFAULT now(),   -- lần cuối đọc tab
    PRIMARY KEY (nguon_id, tab)
);

-- Nhật ký mỗi lần kéo
CREATE TABLE IF NOT EXISTS lan_chay (
    id          bigserial PRIMARY KEY,
    bat_dau     timestamptz NOT NULL DEFAULT now(),
    ket_thuc    timestamptz,
    trang_thai  text NOT NULL DEFAULT 'đang chạy',   -- đang chạy / xong / lỗi
    ghi_chu     text
);

CREATE TABLE IF NOT EXISTS lan_chay_tab (
    lan_chay_id  bigint NOT NULL REFERENCES lan_chay(id) ON DELETE CASCADE,
    nguon_id     int    NOT NULL REFERENCES nguon(id) ON DELETE CASCADE,
    tab          text   NOT NULL,
    so_dong      int,
    thay_doi     boolean,        -- nội dung có khác lần trước không
    ket_qua      text NOT NULL,  -- ghi mới / không đổi / tab bị xóa / lỗi: ...
    PRIMARY KEY (lan_chay_id, nguon_id, tab)
);

-- 4 nguồn ban đầu: CHỈ seed khi bảng nguon đang rỗng (DB mới). Không xét theo tên, vì nguồn đổi tên
-- (vd "Kho Hana 7939" → "7939") hay "Thay file mới" sẽ bị seed tạo lại mỗi lần deploy.
INSERT INTO nguon (ten, kieu, spreadsheet_id, tu_ngay, ghi_chu)
SELECT * FROM (VALUES
 ('Tổng hợp kho c Jen',    'JEN',    '10nNYK3wdl_pgPc03qE-r2UDbORwV0YZeetLxZqUrgR0', NULL::date, 'File gom, tab TONG_HOP (cột A = tab gốc)'),
 ('Tổng hợp noname c Jen', 'NONAME', '18hVAvpv9Uf8u7VpzvEAA7Rsfv_vTIVjdS46DT6zKrSI', NULL::date, 'File gom, tab TONG_HOP'),
 ('Kho Hana 7939',         'HANA',   '1Dy_3YgTZIItOy3KtRKvxlpF6ozI6-aIa-s1qDM6yLgM', NULL::date, 'File gốc 2026 TYSON 7939'),
 ('Hàng về VN',            'VN',     '15_-jRWQG5zVMQLdLtgG7zcz2zJFqmpuxXG_jOZA5zEE', '2026-08-01'::date, 'Ngày cột A lưu dạng yyyy-mm-dd')
) AS v(ten, kieu, spreadsheet_id, tu_ngay, ghi_chu)
WHERE NOT EXISTS (SELECT 1 FROM nguon)
ON CONFLICT (ten) DO NOTHING;

-- Xem nhanh: mỗi nguồn có bao nhiêu tab/dòng, cập nhật lúc nào
CREATE OR REPLACE VIEW v_tong_quan_nguon AS
SELECT n.ten, count(t.tab) AS so_tab, coalesce(sum(t.so_dong),0) AS so_dong,
       max(t.cap_nhat_luc) AS noi_dung_doi_luc, max(t.kiem_tra_luc) AS kiem_tra_luc
FROM nguon n LEFT JOIN raw_tab t ON t.nguon_id = n.id
GROUP BY n.ten ORDER BY n.ten;
