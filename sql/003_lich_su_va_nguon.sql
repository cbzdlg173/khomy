-- Bước 1c: lưu lịch sử dòng (lần đầu thấy, dòng bị xóa) + quản lý nguồn bằng link.
-- Chạy lại nhiều lần không sao.

-- Mỗi dòng: lần đầu hệ thống thấy dòng này (giữ nguyên qua các lần đọc, kể cả khi dòng bị dời vị trí)
ALTER TABLE raw_dong ADD COLUMN IF NOT EXISTS lan_dau_thay timestamptz NOT NULL DEFAULT now();

-- Dòng từng có trong file kho rồi biến mất (kho xóa). Giữ mãi, kể cả khi nguồn bị xóa.
CREATE TABLE IF NOT EXISTS dong_da_xoa (
    id            bigserial PRIMARY KEY,
    nguon_id      int REFERENCES nguon(id) ON DELETE SET NULL,
    nguon_ten     text NOT NULL,
    tab           text NOT NULL,
    dong          int,                 -- số dòng lúc còn trong file
    o             text[] NOT NULL,     -- nội dung gốc của dòng
    ma            text[] NOT NULL,     -- các mã tracking trong dòng (để tìm nhanh)
    lan_dau_thay  timestamptz,
    con_o_tab     text[] NOT NULL DEFAULT '{}',   -- tab khác vẫn còn mã này (vd đã lên tab chuyến); rỗng = mất hẳn khỏi file
    xoa_luc       timestamptz NOT NULL DEFAULT now(),   -- lúc phát hiện bị xóa
    lan_chay_id   bigint
);
CREATE INDEX IF NOT EXISTS dong_da_xoa_xoa_luc ON dong_da_xoa (xoa_luc DESC);
CREATE INDEX IF NOT EXISTS dong_da_xoa_ma ON dong_da_xoa USING gin (ma);

-- Nguồn: lưu link gốc, ngày thêm, ngày đưa vào lưu trữ (khi thay bằng file khác)
ALTER TABLE nguon ADD COLUMN IF NOT EXISTS link text;
ALTER TABLE nguon ADD COLUMN IF NOT EXISTS them_luc timestamptz NOT NULL DEFAULT now();
ALTER TABLE nguon ADD COLUMN IF NOT EXISTS luu_tru_luc timestamptz;
ALTER TABLE nguon ADD COLUMN IF NOT EXISTS thay_bang int REFERENCES nguon(id);
UPDATE nguon SET link = 'https://docs.google.com/spreadsheets/d/' || spreadsheet_id || '/edit' WHERE link IS NULL;

-- Tìm nhanh trong dữ liệu thô
CREATE INDEX IF NOT EXISTS raw_dong_nguon_tab ON raw_dong (nguon_id, tab, dong);
