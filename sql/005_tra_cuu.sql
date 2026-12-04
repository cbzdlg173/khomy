-- Gọn web: cột ngày (tách từ chữ d/m/yyyy) để lọc Tổng quan theo ngày + tra tracking.
-- Chạy lại nhiều lần không sao. Điền giá trị: chạy lại `python -m khomy.xu_ly`.
ALTER TABLE ket_qua ADD COLUMN IF NOT EXISTS ve_kho_ngay date;   -- ngày trong NgayVeKho
ALTER TABLE ket_qua ADD COLUMN IF NOT EXISTS dong_ngay   date;   -- ngày trong Ngày đóng chuyến
CREATE INDEX IF NOT EXISTS ket_qua_ve_kho_ngay ON ket_qua (ve_kho_ngay);
CREATE INDEX IF NOT EXISTS ket_qua_dong_ngay   ON ket_qua (dong_ngay);
