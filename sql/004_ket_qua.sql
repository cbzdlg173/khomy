-- Bước 2: bảng kết quả xử lý (mỗi lần đọc xong thì làm lại toàn bộ cho từng file Jen).
CREATE TABLE IF NOT EXISTS ket_qua (
    nguon_id     int  NOT NULL REFERENCES nguon(id) ON DELETE CASCADE,
    stt          int  NOT NULL,
    tracking     text NOT NULL DEFAULT '',
    note         text NOT NULL DEFAULT '',
    ngay_ve_kho  text NOT NULL DEFAULT '',
    tracking_doi text NOT NULL DEFAULT '',
    kho          text NOT NULL DEFAULT '',
    chuyen       text NOT NULL DEFAULT '',
    ngay_dong    text NOT NULL DEFAULT '',
    track_dong   text NOT NULL DEFAULT '',
    repack1      text NOT NULL DEFAULT '',
    repack2      text NOT NULL DEFAULT '',
    thung        text NOT NULL DEFAULT '',
    noname       text NOT NULL DEFAULT '',
    mau          text NOT NULL DEFAULT '',   -- xanh / chua_xep / khong_scan / gio_tren
    cach_khop    text NOT NULL DEFAULT '',   -- khop / doi / wm / duoi / gop / tach
    PRIMARY KEY (nguon_id, stt)
);

CREATE TABLE IF NOT EXISTS ket_qua_tong (
    nguon_id  int PRIMARY KEY REFERENCES nguon(id) ON DELETE CASCADE,
    luc       timestamptz NOT NULL DEFAULT now(),
    thong_ke  jsonb NOT NULL DEFAULT '{}'
);
