"""Tra tracking cho API /api/tra (Apps Script của Sheet "Theo dõi chuyến" gọi vào).

Khớp đúng quy luật bước 2 (xu_ly_jen._tao_bo_khop): bỏ ký tự ẩn, 420+ZIP, wm ngắn, đuôi số.
Nguồn tra, theo thứ tự:
  1. ket_qua của mọi file Jen (cả file đã lưu trữ); khớp ở nhiều file thì lấy file mới nhất (them_luc).
     Mỗi dòng được tra theo cột tracking và track_dong (dòng "Không scan", mã kiện gộp, mảnh tách).
  2. Tab SCAN thô của file Hana đang bật (hàng ở Hana chưa lên chuyến Jen nào).
  3. dong_da_xoa: chỉ để ghi chú "kho đã xóa khỏi tab …".
Chỉ mục giữ trong bộ nhớ, dựng lại khi ket_qua_tong / dữ liệu thô Hana đổi.
"""
import datetime as dt
import logging
import time

from . import xu_ly, xu_ly_jen as xj

log = logging.getLogger("khomy.tra")
VN = dt.timezone(dt.timedelta(hours=7))
TOI_DA = 2000
COT = ["tracking", "note", "ngay_ve_kho", "tracking_doi", "kho", "chuyen", "ngay_dong",
       "track_dong", "repack1", "repack2", "thung", "noname", "mau", "cach_khop"]


class _H:
    """Một dòng ket_qua dưới dạng 'hàng' cho _tao_bo_khop."""
    __slots__ = ("id", "tracking", "khoa", "khoa_doi", "ngay_dt")

    def __init__(self, i, r):
        self.id = i
        self.tracking = xj.hien_thi(r["tracking"] or r["track_dong"])
        self.khoa = set()
        for x in (r["tracking"], r["track_dong"]):
            if xj.la_ma(x):
                self.khoa |= xj.cac_khoa(x)
        self.khoa_doi = set()
        self.ngay_dt = None


_bo = {"phien_ban": None}


def _phien_ban(cur):
    cur.execute("""SELECT (SELECT max(luc) FROM ket_qua_tong),
                          (SELECT count(*) FROM ket_qua_tong),
                          (SELECT max(t.cap_nhat_luc) FROM raw_tab t JOIN nguon n ON n.id = t.nguon_id
                             WHERE n.bat AND n.kieu = 'HANA'),
                          (SELECT string_agg(id::text, ',' ORDER BY id) FROM nguon WHERE bat AND kieu = 'HANA')""")
    return cur.fetchone()


def _dung(conn):
    """Dựng (hoặc lấy lại) chỉ mục. Trả dict bộ tra."""
    with conn.cursor() as cur:
        pb = _phien_ban(cur)
        if _bo["phien_ban"] == pb:
            return _bo
        t0 = time.time()
        cur.execute("""SELECT k.nguon_id, n.ten AS nguon, n.them_luc, k.stt, """ +
                    ", ".join("k." + c for c in COT) + """, k.ve_kho_ngay, k.dong_ngay
                       FROM ket_qua k JOIN nguon n ON n.id = k.nguon_id
                       WHERE n.kieu = 'JEN' ORDER BY k.nguon_id, k.stt""")
        cols = [c.name for c in cur.description]
        dong = [dict(zip(cols, r)) for r in cur.fetchall()]
    hang = [_H(i, r) for i, r in enumerate(dong)]
    hana = xj.doc_hana(xu_ly._hana(conn), 0)
    _bo.update(phien_ban=pb, dong=dong, khop=xj._tao_bo_khop(hang),
               hana=hana, khop_hana=xj._tao_bo_khop(hana),
               cap_nhat_luc=pb[0])
    log.info("Dựng chỉ mục tra: %d dòng ket_qua, %d mã Hana | %.1fs", len(dong), len(hana), time.time() - t0)
    return _bo


# ---------------- trạng thái ----------------
def _ngay(d):
    return d.strftime("%d/%m/%Y") if d else ""


def _ngay_ngan(s):
    d = xj.doc_ngay(s)
    return d.strftime("%d/%m") if d else ""


def _da_dong(r):
    s = f"Đã đóng chuyến {r['chuyen']}"
    if r["thung"]:
        s += f" – thùng {r['thung']}"
    if r["dong_ngay"]:
        s += f" – {_ngay(r['dong_ngay'])}"
    return s


def _chua_xep(r, hom_nay):
    s = "Chưa xếp chuyến"
    if r["ve_kho_ngay"]:
        s += f" – tồn {(hom_nay - r['ve_kho_ngay']).days} ngày"
    return s + (f" (kho {r['kho']})" if r["kho"] else "")


def _duy_nhat(ds):
    ra = []
    for x in ds:
        if x not in ra:
            ra.append(x)
    return ra


def trang_thai(rows, hom_nay):
    """rows: các dòng ket_qua của một mã (cùng một file). Trả (trang_thai, loai)."""
    thuong = [r for r in rows if r["note"] != xj.KHONG_SCAN]
    if not thuong:
        return "Không scan – " + "; ".join(_duy_nhat("đ" + _da_dong(r)[1:] for r in rows)), "khong_scan"
    tach = [r for r in thuong if r["cach_khop"] == "tach"]
    if tach:
        chuyen = _duy_nhat(r["chuyen"] for r in tach)
        return f"Tách {len(tach)} kiện: " + ", ".join(chuyen), "tach"
    dong = [r for r in thuong if r["chuyen"] != xj.CHUA_XEP]
    chua = [r for r in thuong if r["chuyen"] == xj.CHUA_XEP]
    phan = _duy_nhat(_da_dong(r) for r in dong) + _duy_nhat(_chua_xep(r, hom_nay) for r in chua)
    return "; ".join(phan), ("da_dong" if dong else "chua_xep")


def _dong_ra(r):
    return {c: r[c] for c in COT} | {"nguon": r["nguon"]}


def tra(conn, ds_ma, hom_nay=None):
    """ds_ma: list chuỗi (giữ thứ tự, ô trống trả trạng thái rỗng). Trả dict cho API."""
    hom_nay = hom_nay or dt.datetime.now(VN).date()
    bo = _dung(conn)
    kq, can_xoa = [], []
    nho = {}
    for ma in ds_ma:
        ma = "" if ma is None else str(ma)
        if ma in nho:
            kq.append(nho[ma])
            continue
        x = {"ma": ma, "trang_thai": "", "loai": "", "nguon": "", "cung_co_o": [], "dong": []}
        if not xj.chuan(ma):
            kq.append(x)
            continue
        khop = bo["khop"](ma)
        if khop:
            theo_file = {}
            for h, _ in khop:
                r = bo["dong"][h.id]
                theo_file.setdefault(r["nguon_id"], []).append(r)
            files = sorted(theo_file.values(), key=lambda rs: (rs[0]["them_luc"], rs[0]["nguon_id"]), reverse=True)
            rows = sorted(files[0], key=lambda r: r["stt"])
            x["trang_thai"], x["loai"] = trang_thai(rows, hom_nay)
            x["nguon"] = rows[0]["nguon"]
            x["cung_co_o"] = [rs[0]["nguon"] for rs in files[1:]]
            x["dong"] = [_dong_ra(r) for r in rows]
        else:
            kh = bo["khop_hana"](ma)
            if kh:
                h = kh[0][0]
                giao = h.ghi_chu.replace("Hana chuyển sang", "").strip()
                x["trang_thai"] = (f"Đang ở kho Hana (scan {_ngay_ngan(h.ngay)})"
                                   + (f", đã chuyển sang Jen {giao}" if giao else "") + ", chưa đóng chuyến")
                x["loai"], x["nguon"] = "hana", "Kho Hana (SCAN)"
                x["dong"] = [{c: "" for c in COT} | {
                    "tracking": h.tracking, "note": h.ghi_chu, "ngay_ve_kho": h.ngay, "tracking_doi": h.doi,
                    "kho": "Hana", "chuyen": xj.CHUA_XEP, "mau": "hana", "nguon": "Kho Hana (SCAN)"}]
            else:
                x["trang_thai"], x["loai"] = "Không tìm thấy", "khong_thay"
                can_xoa.append(x)
        nho[ma] = x
        kq.append(x)
    if can_xoa:
        _ghi_chu_da_xoa(conn, can_xoa)
    return {"cap_nhat_luc": bo["cap_nhat_luc"], "so_ma": len(kq), "ket_qua": kq}


def _ghi_chu_da_xoa(conn, ds):
    """Thêm "(kho đã xóa khỏi tab X ngày …)" cho mã không tìm thấy mà từng có trong dong_da_xoa."""
    khoa = {}
    for x in ds:
        for k in xj.cac_khoa(x["ma"]) | {xj.hien_thi(x["ma"]).upper()}:
            khoa.setdefault(k, []).append(x)
    with conn.cursor() as cur:
        cur.execute("""SELECT nguon_ten, tab, ma, xoa_luc FROM dong_da_xoa
                       WHERE ma && %s::text[] ORDER BY xoa_luc DESC""", (list(khoa),))
        for nguon_ten, tab, ma, xoa_luc in cur.fetchall():
            for m in ma:
                for x in khoa.get(m, ()):
                    if "đã xóa" not in x["trang_thai"]:
                        x["trang_thai"] += (f" (kho đã xóa khỏi tab {tab} – {nguon_ten}"
                                            f" ngày {xoa_luc.astimezone(VN):%d/%m/%Y})")
