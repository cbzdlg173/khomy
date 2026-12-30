"""Chạy bước 2 cho mọi file Jen đang bật, rồi file 7939 (kiểu HANA) đang bật; ghi vào bảng ket_qua.
File 7939 chạy sau vì cần ket_qua Jen để biết hàng đã giao sang Jen lên chuyến nào.

Chạy tay:  venv/bin/python -m khomy.xu_ly
Tự động:   gọi ở cuối khomy.ingest (sau mỗi lần đọc 5h/6h/8h/9h/11h hoặc bấm "Chạy ngay").
"""
import json
import logging
import sys
import time

from . import config, vet_duoi, xu_ly_7939, xu_ly_jen

log = logging.getLogger("khomy.xu_ly")
COT_DB = ["tracking", "note", "ngay_ve_kho", "tracking_doi", "kho", "chuyen", "ngay_dong",
          "track_dong", "repack1", "repack2", "thung", "noname", "mau", "cach_khop"]


def _tabs(conn, nguon_id):
    tabs = {}
    with conn.cursor() as cur:
        cur.execute("SELECT tab, o FROM raw_dong WHERE nguon_id = %s ORDER BY tab, dong", (nguon_id,))
        for tab, o in cur.fetchall():
            tabs.setdefault(tab, []).append(o)
    return tabs


def _so_dong(conn, nguon_id):
    """{tab: [số dòng thật trên sheet]} cùng thứ tự với _tabs (để báo dòng, vd kiểm thùng Scan Giao Tri)."""
    ra = {}
    with conn.cursor() as cur:
        cur.execute("SELECT tab, dong FROM raw_dong WHERE nguon_id = %s ORDER BY tab, dong", (nguon_id,))
        for tab, dong in cur.fetchall():
            ra.setdefault(tab, []).append(dong)
    return ra


# Tab noname được đọc (tra + tìm tracking gốc kiện tách). Đã kiểm bố cục 05/12/2026: A ngày giờ, B mã, C mã phụ;
# HOLD có dòng chỉ có mã ở C. Tab mới thêm vào file noname KHÔNG tự được đọc: kiểm bố cục rồi thêm tên vào đây.
TAB_NONAME = ["VN", "MY", "AMAZON CASE", "RETURN SENDER", "HOLD"]


def _noname(conn):
    with conn.cursor() as cur:
        cur.execute("""SELECT d.o FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
                       WHERE n.bat AND n.kieu = 'NONAME' AND upper(trim(d.tab)) = 'VN'
                       ORDER BY n.id, d.dong""")
        return [r[0] for r in cur.fetchall()]


def _noname_tat_ca(conn):
    """[(tab, ô)] các tab TAB_NONAME của mọi file NONAME đang bật."""
    with conn.cursor() as cur:
        cur.execute("""SELECT d.tab, d.o FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
                       WHERE n.bat AND n.kieu = 'NONAME' AND upper(trim(d.tab)) = ANY(%s)
                       ORDER BY n.id, d.tab, d.dong""", (TAB_NONAME,))
        return cur.fetchall()


def _hana(conn):
    """Tab của mọi file kiểu HANA đang bật (tên tab kèm tên file để không trùng)."""
    tabs = {}
    with conn.cursor() as cur:
        cur.execute("""SELECT n.ten, d.tab, d.o FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
                       WHERE n.bat AND n.kieu = 'HANA' ORDER BY n.id, d.tab, d.dong""")
        for ten, tab, o in cur.fetchall():
            tabs.setdefault(f"{ten} | {tab}", []).append(o)
    return tabs


def _ngay(s):
    d = xu_ly_jen.doc_ngay(s)
    return d.date() if d else None


def _ghi(conn, nid, ten, ra, tk, t0):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM ket_qua WHERE nguon_id = %s", (nid,))
        with cur.copy("COPY ket_qua (nguon_id, stt, " + ", ".join(COT_DB) +
                      ", ve_kho_ngay, dong_ngay) FROM STDIN") as cp:
            for i, r in enumerate(ra, 1):
                cp.write_row((nid, i, *[r[c] for c in COT_DB],
                              _ngay(r["ngay_ve_kho"]), _ngay(r["ngay_dong"])))
        cur.execute("""INSERT INTO ket_qua_tong (nguon_id, luc, thong_ke) VALUES (%s, now(), %s)
                       ON CONFLICT (nguon_id) DO UPDATE SET luc = now(), thong_ke = EXCLUDED.thong_ke""",
                    (nid, json.dumps(tk, ensure_ascii=False)))
    conn.commit()
    log.info("Xử lý %s: %d dòng, chưa xếp chuyến %d, không scan %d | %.1fs",
             ten, tk["dong_ra"], tk["chua_xep"], tk["khong_scan"], time.time() - t0)


def _jen_rows(conn):
    with conn.cursor() as cur:
        cur.execute("""SELECT k.tracking, k.tracking_doi, k.track_dong, k.chuyen, k.ngay_dong, k.thung, k.repack1, k.note
                       FROM ket_qua k JOIN nguon n ON n.id = k.nguon_id WHERE n.kieu = 'JEN'""")
        cols = [c.name for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def chay(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT id, ten, kieu FROM nguon WHERE bat AND kieu IN ('JEN', 'HANA') ORDER BY kieu <> 'JEN', id")
        ds = cur.fetchall()
    nn = _noname(conn)
    nn_tat_ca = _noname_tat_ca(conn)
    hana = _hana(conn)
    jen = None
    for nid, ten, kieu in ds:
        t0 = time.time()
        try:
            if kieu == "JEN":
                ra, tk = xu_ly_jen.xu_ly(_tabs(conn, nid), nn, hana, nn_tat_ca)
            else:
                if jen is None:
                    jen = _jen_rows(conn)
                ra, tk = xu_ly_7939.xu_ly(_tabs(conn, nid), nn, jen, _so_dong(conn, nid))
            v = vet_duoi.vet(ra)                # khớp đuôi vét: Không scan ↔ Chưa xếp, đuôi 10→6 duy nhất
            tk.update(vet_duoi=v["theo_n"], vet_duoi_cap=v["cap"][:300], dong_ra=len(ra),
                      chua_xep=sum(1 for r in ra if r["chuyen"] == xu_ly_jen.CHUA_XEP),
                      khong_scan=sum(1 for r in ra if r["note"] == xu_ly_jen.KHONG_SCAN))
            _ghi(conn, nid, ten, ra, tk, t0)
        except Exception:
            conn.rollback()
            log.exception("Xử lý %s lỗi", ten)


def main():
    import psycopg
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with psycopg.connect(config.DATABASE_URL) as conn:
        chay(conn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
