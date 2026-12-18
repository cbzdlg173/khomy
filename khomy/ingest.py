"""Bước 1: kéo nguyên văn dữ liệu các file Google Sheet nguồn vào database khomy.

Chạy:  python -m khomy.ingest            (mọi nguồn đang bật)
       python -m khomy.ingest --nguon VN  (chỉ một kiểu nguồn)
"""
import argparse
import logging
import sys
import time

import datetime as dt

from . import config, db, lich_su, transform
from .sheets import Sheets

log = logging.getLogger("khomy.ingest")


def keo_mot_nguon(conn, sh, rid, nguon):
    nid, ten, kieu, sid = nguon[:4]
    t0 = time.time()
    tieu_de, tabs = sh.danh_sach_tab(sid)
    cu = db.van_tay_hien_tai(conn, nid)
    values = sh.doc_tabs(sid, tabs, config.TABS_PER_REQUEST)

    tab_moi, van_tay = {}, {}
    for i, tab in enumerate(tabs):
        serial = sh.doc_cot_a_goc(sid, tab) if (kieu == "VN" and i == 0) else None
        tab_moi[tab] = transform.chuan_bi_tab(values.get(tab, []), serial)
        van_tay[tab] = transform.dau_van_tay(tab_moi[tab])

    doi = {t for t in tabs if cu.get(t) != van_tay[t]}
    bi_xoa_tab = set(cu) - set(tabs)
    so_dong = sum(len(r) for r in tab_moi.values())
    xoa = []

    if doi or bi_xoa_tab:
        ghi, xoa = lich_su.so_sanh(db.lay_dong(conn, nid), tab_moi, doi | bi_xoa_tab, dt.datetime.now(dt.timezone.utc))
        for tab in tabs:
            if tab in doi:
                db.ghi_tab(conn, nid, tab, ghi[tab], van_tay[tab])
                db.ghi_nhat_ky_tab(conn, rid, nid, tab, len(ghi[tab]), True, "ghi mới")
        for tab in bi_xoa_tab:
            db.xoa_tab(conn, nid, tab)
            db.ghi_nhat_ky_tab(conn, rid, nid, tab, 0, True, "tab bị xóa")
        db.ghi_dong_da_xoa(conn, nid, ten, rid, xoa)

    for tab in tabs:
        if tab not in doi:
            db.danh_dau_da_kiem_tra(conn, nid, tab)
            db.ghi_nhat_ky_tab(conn, rid, nid, tab, len(tab_moi[tab]), False, "không đổi")

    log.info("%s (%s): %d tab, %d dòng | ghi mới %d, không đổi %d, tab xóa %d, dòng bị xóa %d | %.1fs",
             ten, tieu_de, len(tabs), so_dong, len(doi), len(tabs) - len(doi), len(bi_xoa_tab), len(xoa), time.time() - t0)
    return f"{ten}: {len(tabs)} tab, {so_dong} dòng, ghi mới {len(doi)}, dòng bị xóa {len(xoa)}"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--nguon", help="chỉ chạy kiểu nguồn này (JEN/HANA/NONAME/VN)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    conn = db.ket_noi()
    if not db.khoa_chay(conn):
        log.warning("Đang có một lần kéo khác chạy, bỏ qua lần này.")
        return 0
    rid = db.bat_dau_lan_chay(conn)
    ket_noi_gg = {}   # mỗi loại tài khoản tạo 1 kết nối
    tom_tat, loi = [], []
    for nguon in db.ds_nguon(conn):
        if args.nguon and nguon[2] != args.nguon.upper():
            continue
        try:
            tk = nguon[4] or "bot"
            if tk not in ket_noi_gg:
                ket_noi_gg[tk] = Sheets(tk)
            tom_tat.append(keo_mot_nguon(conn, ket_noi_gg[tk], rid, nguon))
        except Exception as e:  # một nguồn lỗi không làm hỏng các nguồn khác
            conn.rollback()
            log.exception("Lỗi khi kéo %s", nguon[1])
            loi.append(f"{nguon[1]}: {e}")
            db.ghi_nhat_ky_tab(conn, rid, nguon[0], "(cả file)", None, None, f"lỗi: {e}"[:500])
    db.ket_thuc_lan_chay(conn, rid, "lỗi" if loi else "xong", " | ".join(tom_tat + loi))
    db.don_nhat_ky(conn)
    from . import ghi_chua_xep, xu_ly       # bước 2: làm lại bảng kết quả từ dữ liệu vừa đọc
    xu_ly.chay(conn)
    kq = ghi_chua_xep.chay_an_toan(conn)    # tab "Chưa xếp chuyến" của Sheet Theo dõi chuyến (lỗi chỉ ghi nhật ký)
    if kq:
        db.them_ghi_chu(conn, rid, kq)
    from . import up_web                    # tự up web tracking: mã mới so với web_upload (lỗi chỉ ghi nhật ký)
    kq = up_web.chay_an_toan(conn)
    if kq:
        db.them_ghi_chu(conn, rid, kq)
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())
