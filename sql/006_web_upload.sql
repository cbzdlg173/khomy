-- Tự up web tracking.fastexpress.com.vn (khomy.up_web, 18/12/2026). Chạy lại nhiều lần không sao.
-- Mỗi mã chỉ up 1 lần cho mỗi loại (web gộp theo Tracking: up lại sẽ ghi đè dòng cũ).
CREATE TABLE IF NOT EXISTS web_upload (
    tracking     text NOT NULL,
    loai         text NOT NULL CHECK (loai IN ('ve_kho', 'dong_hang')),
    ngay         date,
    chuyen       text NOT NULL DEFAULT '',
    uploaded_at  timestamptz NOT NULL DEFAULT now(),
    file_name    text NOT NULL,                 -- 'BASELINE' = có sẵn lúc bật tính năng, không up
    UNIQUE (tracking, loai)
);
CREATE INDEX IF NOT EXISTS web_upload_up_luc ON web_upload (uploaded_at DESC);

-- Mã rác ("cần xem"): ghi tab Up web 1 lần, không up.
CREATE TABLE IF NOT EXISTS web_upload_can_xem (
    tracking   text PRIMARY KEY,
    ly_do      text NOT NULL DEFAULT '',
    chuyen     text NOT NULL DEFAULT '',
    thay_luc   timestamptz NOT NULL DEFAULT now(),
    file_name  text NOT NULL DEFAULT ''        -- 'BASELINE' = có sẵn lúc bật tính năng
);

-- Nhật ký mỗi lần chạy up (tab Up web G2 + kiểm tra).
CREATE TABLE IF NOT EXISTS web_upload_lan (
    id         bigserial PRIMARY KEY,
    luc        timestamptz NOT NULL DEFAULT now(),
    dry_run    boolean NOT NULL,
    ket_qua    text NOT NULL,                   -- OK / lỗi / không có mã mới
    so_ve_kho  int NOT NULL DEFAULT 0,
    so_dong    int NOT NULL DEFAULT 0,
    so_can_xem int NOT NULL DEFAULT 0,
    file_ve_kho  text,
    file_dong    text,
    ghi_chu    text
);
