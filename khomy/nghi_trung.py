"""Nghi trùng (chốt 30/12/2026, docs/yeu-cau-7939-tri-va-khop-vn.md mục C.7).

Mã lệch 1–2 ký tự với một mã đã về VN (file Hàng về VN) hoặc đã lên chuyến (ket_qua Jen / 7939): KHÔNG tự khớp,
chỉ ghi Note "nghi trùng: 1NSCX0507029170 (về VN 26/11/2026 – V65+H6)".
- So từng khóa cac_khoa (cả lõi 420+ZIP) cùng độ dài, ≥ 10 ký tự.
- Bỏ khi mọi chỗ lệch nằm trong 4 ký tự cuối (nhãn liền số cùng người gửi, khác nhau ở số cuối + số kiểm tra).
- Tìm nhanh: chia khóa làm 3 đoạn, lệch ≤ 2 ký tự thì ít nhất một đoạn trùng hẳn.
- Mã ngắn 7–9 ký tự (kho ghi đuôi, vd 4111453) lệch ĐÚNG 1 ký tự với đuôi cùng độ dài của mã dài (34411453 ->
  4411453), chỗ lệch không nằm trong 4 ký tự cuối -> cũng "nghi trùng" (thêm 30/12/2026).
"""
from . import ve_vn
from .xu_ly_7939 import GIAO_JEN
from .xu_ly_jen import CHUA_XEP, cac_khoa, hien_thi

DO_DAI_MIN = 10
NGAN = (7, 8, 9)
_bo = {"phien_ban": None, "cm": None}


def _cat(n):
    return [(0, n // 3), (n // 3, 2 * n // 3), (2 * n // 3, n)]


class ChiMuc:
    def __init__(self):
        self.o = {}         # (độ dài, đoạn, chữ) -> {chỉ số}
        self.ds = []        # (khóa, mã hiển thị, khóa của mã, mô tả)
        self.ngan = {}      # (độ dài, nửa, chữ) -> {chỉ số} cho mã ngắn 7–9 ký tự

    def them(self, ma, mo_ta):
        ks = cac_khoa(ma)
        for k in ks:
            if len(k) in NGAN and any(c.isdigit() for c in k):
                i = len(self.ds)
                self.ds.append((k, hien_thi(ma), ks, mo_ta))
                n = len(k)
                for j, (a, b) in enumerate(((0, n // 2), (n // 2, n))):
                    self.ngan.setdefault((n, j, k[a:b]), set()).add(i)
            if len(k) >= DO_DAI_MIN:
                i = len(self.ds)
                self.ds.append((k, hien_thi(ma), ks, mo_ta))
                for j, (a, b) in enumerate(_cat(len(k))):
                    self.o.setdefault((len(k), j, k[a:b]), set()).add(i)

    def tim(self, *ma):
        """-> [(mã, mô tả)] các mã nghi trùng (không gồm chính các mã đã cho)."""
        ks = set()
        for m in ma:
            ks |= cac_khoa(m)
        ra, da = [], set()
        for k in ks:
            ung = set()
            if len(k) < DO_DAI_MIN:
                _cat_k = []
            else:
                _cat_k = _cat(len(k))
            for j, (a, b) in enumerate(_cat_k):
                ung |= self.o.get((len(k), j, k[a:b]), set())
            for i in sorted(ung):
                k2, hien, ks2, mo_ta = self.ds[i]
                lech = [p for p in range(len(k)) if k[p] != k2[p]]
                if not 1 <= len(lech) <= 2 or min(lech) >= len(k) - 4 or ks2 & ks or hien.upper() in da:
                    continue
                da.add(hien.upper())
                ra.append((hien, mo_ta))
            for n in NGAN:                      # mã ngắn lệch 1 ký tự với đuôi n ký tự
                if len(k) <= n:
                    continue
                t = k[-n:]
                ung = self.ngan.get((n, 0, t[:n // 2]), set()) | self.ngan.get((n, 1, t[n // 2:]), set())
                for i in sorted(ung):
                    k2, hien, ks2, mo_ta = self.ds[i]
                    lech = [p for p in range(n) if t[p] != k2[p]]
                    if len(lech) != 1 or lech[0] >= n - 4 or ks2 & ks or hien.upper() in da:
                        continue
                    da.add(hien.upper())
                    ra.append((hien, mo_ta))
        return ra


def note(ds):
    return "; ".join(f"nghi trùng: {m} ({t})" for m, t in ds)


def dung(vn, dong_kq):
    """vn: ve_vn.ChiMuc; dong_kq: các dòng ket_qua (dict tracking, tracking_doi, track_dong, chuyen, note)."""
    cm, da = ChiMuc(), set()
    for v in vn.values():
        if v[2] not in da:
            da.add(v[2])
            cm.them(v[2], ve_vn.note(v))
    for r in dong_kq:
        ch = r["chuyen"] or ""
        if not ch or ch == CHUA_XEP or ch.startswith(GIAO_JEN):
            continue
        for m in (r["tracking"], r["track_dong"], r["tracking_doi"]):
            if m and m.upper() not in da:
                da.add(m.upper())
                cm.them(m, f"chuyến {ch.strip()}")
    return cm


def chi_muc(conn):
    """ChiMuc nhớ lại theo phiên bản dữ liệu VN + ket_qua."""
    vn = ve_vn.chi_muc(conn)
    pb = ve_vn._bo["phien_ban"]
    if _bo["phien_ban"] == pb and _bo["cm"] is not None:
        return _bo["cm"]
    with conn.cursor() as cur:
        cur.execute("""SELECT k.tracking, k.tracking_doi, k.track_dong, k.chuyen, k.note FROM ket_qua k
                       JOIN nguon n ON n.id = k.nguon_id WHERE n.kieu IN ('JEN', 'HANA')""")
        cols = [c.name for c in cur.description]
        dong = [dict(zip(cols, r)) for r in cur.fetchall()]
    _bo.update(phien_ban=pb, cm=dung(vn, dong))
    return _bo["cm"]
