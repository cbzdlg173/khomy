"""Hàng đã về VN: chỉ mục tracking của nguồn kiểu VN (file "Hàng về VN", chốt 05/12/2026).

Bố cục tab dữ liệu (tab có tiêu đề "TRACKING" ở cột D; Sheet2 = danh sách ngành hàng, bỏ):
  A Ngày hàng về (yyyy-mm-dd) | B BÊN | C Chuyến ("V65+H6- 7121") | D TRACKING | E kg | F DETAIL | G ngành hàng | H khách hàng.
- File chỉ giữ dữ liệu 2026 (người dùng đã xóa 2024–2025 trên sheet).
- Ô ngày trống hoặc không phải yyyy-mm-dd (vài dòng ghi kiểu Mỹ 10/27/2026) -> ngày sớm nhất của cùng chuyến.
- Ô dính 2 tracking (vd "C12215424515773C12215320891962") -> tách theo mẫu C + 14 số.
- Khớp theo cac_khoa (đúng mã + dạng 420/ZIP), KHÔNG khớp đuôi số / wm.
- Mã về VN nhiều lượt -> lấy lượt mới nhất. Mã vạch FedEx 34 số khớp bằng 12 số cuối (cac_khoa).
Sửa 30/12/2026 (docs/yeu-cau-7939-tri-va-khop-vn.md):
- Chuyến: phần trước " - 7121" ("V73 - 7121 -3-2" -> "V73").
- Ngày trống / sai dạng / tương lai: vẫn khớp, lấy ngày sớm nhất hợp lệ của cùng chuyến, Note "ngày VN lỗi".
- Không khớp đúng mã thì (tim, duoi=True): wm (X12345 ↔ X12345E678, dạng đảo E1090E43912; mã VN duy nhất) ->
  đuôi 2 chiều tối thiểu 6 ký tự (mã ngắn là đuôi của mã dài): duy nhất cả hai phía (mã VN lặp cùng mã tính là 1;
  phía ta = mọi mã trong ket_qua); đuôi 6–7 ký tự còn cần ngày về VN sau ngày scan.
Chỉ mục nhớ trong tiến trình, dựng lại khi raw_tab của nguồn VN hoặc ket_qua_tong đổi.
"""
import bisect
import datetime as dt
import re

from . import xu_ly_jen as xj

VN = dt.timezone(dt.timedelta(hours=7))
_re_iso = re.compile(r"\d{4}-\d{2}-\d{2}")
_re_c14 = re.compile(r"C\d{14}")
_re_cat_chuyen = re.compile(r"\s*-\s*\d{3,}")      # " - 7121", "- 7121 -3-2"
_re_chi_zip = re.compile(r"420\d{5}(?:\d{4})?")      # chỉ có 420 + ZIP, không có tracking

_bo = {"phien_ban": None, "khoa": {}}
_LOI = set()            # (mã chuẩn, chuyến) chỉ có ngày lỗi (trống / sai dạng / tương lai)


class ChiMuc(dict):
    """{khóa cac_khoa: (ngày date|None, chuyến, mã chuẩn)} (lượt mới nhất) + chỉ mục phụ cho khớp wm / đuôi."""

    def __init__(self):
        super().__init__()
        self.wm = {}            # "X12345" -> {mã chuẩn VN: v}
        self.dao = []           # khóa VN viết ngược, đã sắp (tìm khóa có đuôi cho trước)
        self.ta = []            # khóa mã của ta (ket_qua) viết ngược, đã sắp
        self.ta_ma = {}         # khóa ngược của ta -> mã chuẩn
        self.loi = set()


def phien_ban(cur):
    cur.execute("""SELECT max(t.cap_nhat_luc), string_agg(DISTINCT n.id::text, ','),
                          (SELECT max(luc) FROM ket_qua_tong)
                   FROM nguon n LEFT JOIN raw_tab t ON t.nguon_id = n.id WHERE n.bat AND n.kieu = 'VN'""")
    return cur.fetchone()


def ten_chuyen(s):
    """'V65+H6- 7121' -> 'V65+H6'; 'V73 - 7121 -3-2' -> 'V73'."""
    return _re_cat_chuyen.split((s or "").strip(), 1)[0].strip()


def _cac_ma(o):
    t = xj.chuan(o[3]) if len(o) > 3 else ""
    if len(t) > 15 and re.fullmatch(r"(?:C\d{14}){2,}", t):
        return _re_c14.findall(t)
    return [o[3]] if t else []


def dung(rows, cua_ta=(), hom_nay=None):
    """rows: các ô dòng dữ liệu (đã bỏ tiêu đề). cua_ta: mọi mã của ta (để xét đuôi duy nhất phía ta).
    Trả ChiMuc {khóa: (ngày date|None, chuyến hiển thị, mã chuẩn)} (lượt mới nhất)."""
    hom_nay = hom_nay or dt.datetime.now(VN).date()

    def ngay_tot(a):
        a = (a or "").strip()
        if _re_iso.fullmatch(a):
            try:
                d = dt.date.fromisoformat(a)
            except ValueError:
                return None
            return d if d <= hom_nay + dt.timedelta(days=1) else None
        return None

    ngay_chuyen = {}
    for o in rows:
        if len(o) > 2 and (d := ngay_tot(o[0])):
            c = ten_chuyen(o[2])
            if c not in ngay_chuyen or d < ngay_chuyen[c]:
                ngay_chuyen[c] = d
    khoa, tot = ChiMuc(), set()
    moi = lambda cu, d: cu is None or (d or dt.date.min) >= (cu[0] or dt.date.min)
    for o in rows:
        if len(o) < 4:
            continue
        c = ten_chuyen(o[2])
        d = ngay_tot(o[0])
        loi = d is None
        if loi:
            d = ngay_chuyen.get(c)
        for ma in _cac_ma(o):
            m = xj.chuan(ma)
            (khoa.loi if loi else tot).add((m, c))
            v = (d, c, m)
            for k in xj.cac_khoa(ma):
                if moi(khoa.get(k), d):
                    khoa[k] = v
            w = xj.wm_goc(m)
            if w and moi(khoa.wm.setdefault(w, {}).get(m), d):
                khoa.wm[w][m] = v
    khoa.loi -= tot
    khoa.dao = sorted(k[::-1] for k in khoa)
    ta = {}
    for x in cua_ta:
        m = xj.chuan(x)
        if len(m) >= 6:
            for k in xj.cac_khoa(x):
                ta.setdefault(k[::-1], m)
    khoa.ta, khoa.ta_ma = sorted(ta), ta
    _LOI.clear()
    _LOI.update(khoa.loi)
    return khoa


def _co_duoi(dao, s):
    """Các khóa (viết ngược, đã sắp) có đuôi s -> list khóa ngược."""
    r = s[::-1]
    i = bisect.bisect_left(dao, r)
    ra = []
    while i < len(dao) and dao[i].startswith(r):
        ra.append(dao[i])
        i += 1
    return ra


def chi_muc(conn):
    """ChiMuc của mọi nguồn VN đang bật (nhớ lại nếu dữ liệu thô VN và ket_qua không đổi)."""
    with conn.cursor() as cur:
        pb = phien_ban(cur)
        if _bo["phien_ban"] == pb:
            return _bo["khoa"]
        cur.execute("""SELECT d.tab, d.o FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
                       WHERE n.bat AND n.kieu = 'VN' ORDER BY n.id, d.tab, d.dong""")
        tabs = {}
        for tab, o in cur.fetchall():
            tabs.setdefault(tab, []).append(o)
        cur.execute("""SELECT k.tracking, k.tracking_doi, k.track_dong FROM ket_qua k
                       JOIN nguon n ON n.id = k.nguon_id WHERE n.kieu IN ('JEN', 'HANA')""")
        cua_ta = [x for r in cur.fetchall() for x in r if x]
    rows = []
    for ds in tabs.values():
        dau = next((i for i, o in enumerate(ds[:5]) if len(o) > 3 and "TRACKING" in o[3].upper()), None)
        if dau is not None:
            rows += ds[dau + 1:]
    _bo.update(phien_ban=pb, khoa=dung(rows, cua_ta))
    return _bo["khoa"]


def tim_chi_tiet(khoa, *ma, duoi=True, ngay_scan=None):
    """Lượt về VN của các mã -> (v, cách, mã của ta đã khớp) với v = (ngày, chuyến, mã chuẩn trong file VN) hoặc None;
    cách: "" (đúng mã, cac_khoa), "wm", "duoi" (đuôi 2 chiều, xem đầu file)."""
    thay = [khoa[k] for m in ma if m for k in xj.cac_khoa(m) if k in khoa]
    if thay:
        return max(thay, key=lambda v: v[0] or dt.date.min), "", ""
    if not duoi or not isinstance(khoa, ChiMuc):
        return None, "", ""
    for m in ma:
        w = xj.wm_goc(m) if m else ""
        if w and len(khoa.wm.get(w, ())) == 1:
            return next(iter(khoa.wm[w].values())), "wm", m
    for m in ma:
        k = xj.chuan(m)
        if len(k) < 6 or not any(c.isdigit() for c in k):
            continue
        dai = {khoa[r[::-1]][2]: khoa[r[::-1]] for r in _co_duoi(khoa.dao, k) if len(r) > len(k)}
        if len(dai) == 1:                       # mã VN dài hơn có đuôi = mã của ta
            v, s = next(iter(dai.values())), k
        elif not dai:                           # mã VN ngắn hơn là đuôi của mã của ta (dài nhất trước)
            n = next((n for n in range(len(k) - 1, 5, -1) if k[-n:] in khoa), 0)
            if not n:
                continue
            v, s = khoa[k[-n:]], k[-n:]
        else:
            continue
        if _re_chi_zip.fullmatch(s):            # mã ngắn chỉ là 420 + ZIP: không phải tracking
            continue
        ks_ta, ks_vn = xj.cac_khoa(k), xj.cac_khoa(v[2])
        khac = {khoa.ta_ma[r] for r in _co_duoi(khoa.ta, s)}
        khac = {x for x in khac if not (xj.cac_khoa(x) & (ks_ta | ks_vn))}
        if khac:                                # phía ta còn mã khác cùng đuôi: không đoán
            continue
        if len(s) <= 7 and not (v[0] and ngay_scan and v[0] > ngay_scan):
            continue
        return v, "duoi", m
    return None, "", ""


def tim(khoa, *ma, duoi=True, ngay_scan=None):
    """Lượt về VN mới nhất của các mã. Trả (ngày, chuyến, mã chuẩn trong file VN) hoặc None."""
    return tim_chi_tiet(khoa, *ma, duoi=duoi, ngay_scan=ngay_scan)[0]


def ngay_loi(v):
    return bool(v) and len(v) > 2 and (v[2], v[1]) in _LOI


def note(v):
    """(ngày, chuyến, mã VN…) -> 'về VN 26/11/2026 – V65+H6' (+ ' (ngày VN lỗi)')."""
    d, c = v[:2]
    return ("về VN" + (f" {d:%d/%m/%Y}" if d else "") + (f" – {c}" if c else "")
            + (" (ngày VN lỗi)" if ngay_loi(v) else ""))


def note_cach(v, cach, ma_ta=""):
    """Ghi chú cách khớp file VN: wm / đuôi -> 'khớp đuôi, mã đủ: …' (mã dài hơn); đúng mã -> ''."""
    if not v or not cach:
        return ""
    if cach == "wm":
        return f"khớp wm, VN ghi {v[2]}"
    ta = xj.chuan(ma_ta)
    if len(v[2]) >= len(ta):
        return f"khớp đuôi, mã đủ: {v[2]}"
    return f"khớp đuôi, mã đủ: {xj.hien_thi(ma_ta)} (VN ghi {v[2]})"


def kien_tach(rows, khoa):
    """rows: mọi dòng kiện tách (cach_khop 'tach', bỏ "Tracking đổi của…") của MỘT mã gốc (cùng file).
    Trả {mã kiện chuẩn: (ngày, chuyến, mã VN, nhãn_gốc)}:
    - kiện có mã kiện trong file Hàng về VN -> lượt về đó (nhãn_gốc False);
    - file VN có chính mã gốc: kiện đã lấp bằng nhãn gốc ở tab chuyến (Note NHAN_GOC) lấy lượt về của mã gốc;
      chưa có kiện nào lấp -> mã gốc = 1 kiện: lấp kiện thiếu số nhỏ nhất (mọi dòng "Chưa xếp chuyến",
      chưa có lượt về VN) (nhãn_gốc True)."""
    ra = {}
    for r in rows:
        v = tim(khoa, r["track_dong"], duoi=False)
        if v:
            ra[xj.chuan(r["track_dong"])] = (*v, False)
    g = tim(khoa, rows[0]["tracking"], duoi=False) if rows else None
    if not g:
        return ra
    lap = [r for r in rows if r["note"] == xj.NHAN_GOC]
    if lap:
        for r in lap:
            ra.setdefault(xj.chuan(r["track_dong"]), (*g, True))
        return ra
    theo = {}
    for r in rows:
        theo.setdefault(xj.chuan(r["track_dong"]), []).append(r)
    so = lambda k: int(m.group(2)) if (m := xj._re_manh.fullmatch(k)) else 999
    thieu = sorted((k for k, ds in theo.items() if k not in ra and all(r["chuyen"] == xj.CHUA_XEP for r in ds)), key=so)
    if thieu:
        ra[thieu[0]] = (*g, True)
    return ra
