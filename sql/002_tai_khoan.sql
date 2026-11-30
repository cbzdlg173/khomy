-- Bước 1b: mỗi nguồn chọn tài khoản đọc: 'bot' (tài khoản dịch vụ) hoặc 'user' (tài khoản fastmuaho đã cấp quyền)
ALTER TABLE nguon ADD COLUMN IF NOT EXISTS tai_khoan text NOT NULL DEFAULT 'bot';
