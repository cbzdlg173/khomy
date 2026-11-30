"""Bước 1: kéo nguyên văn dữ liệu các file Google Sheet nguồn vào database khomy.

Chạy:  python -m khomy.ingest            (mọi nguồn đang bật)
       python -m khomy.ingest --nguon VN  (chỉ một kiểu nguồn)
"""
import argparse
import logging
import sys
import time

from . import config, db, transform
from .sheets import Sheets

log = logging.getLogger("khomy.ingest")


def keo_mot_nguon(conn, sh, rid, nguon):
    nid, ten, kieu, sid = nguon[:4]
    t0 = time.time()
    tieu_de, tabs = sh.danh_sach_tab(sid)
    cu = db.van_tay_hien_tai(conn, nid)
    values = sh.doc_tabs(sid, tabs, config.TABS_PER_REQUEST)
    dem = {"ghi mới": 0, "không đổi": 0, "tab bị xóa": 0, "dòng": 0}

    for i, tab in enumerate(tabs):
        serial = sh.doc_cot_a_goc(sid, tab) if (kieu == "VN" and i == 0) else None
        rows = transform.chuan_bi_tab(values.get(tab, []), serial)
        vt = transform.dau_van_tay(rows)
        dem["dòng"] += len(rows)
        if cu.get(tab) == vt:
            db.danh_dau_da_kiem_tra(conn, nid, tab)
            db.ghi_nhat_ky_tab(conn, rid, nid, tab, len(rows), False, "không đổi")
            dem["không đổi"] += 1
        else:
            db.ghi_tab(conn, nid, tab, rows, vt)
            db.ghi_nhat_ky_tab(conn, rid, nid, tab, len(rows), True, "ghi mới")
            dem["ghi mới"] += 1

    # tab đã bị xóa khỏi file nguồn
    for tab in set(cu) - set(tabs):
        db.xoa_tab(conn, nid, tab)
        db.ghi_nhat_ky_tab(conn, rid, nid, tab, 0, True, "tab bị xóa")
        dem["tab bị xóa"] += 1

    log.info("%s (%s): %d tab, %d dòng | ghi mới %d, không đổi %d, xóa %d | %.1fs",
             ten, tieu_de, len(tabs), dem["dòng"], dem["ghi mới"], dem["không đổi"], dem["tab bị xóa"], time.time() - t0)
    return f"{ten}: {len(tabs)} tab, {dem['dòng']} dòng, ghi mới {dem['ghi mới']}"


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
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())
