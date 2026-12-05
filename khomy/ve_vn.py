"""Hàng đã về VN: chỉ mục tracking của nguồn kiểu VN (file "Hàng về VN", chốt 05/12/2026).

Bố cục tab dữ liệu (tab có tiêu đề "TRACKING" ở cột D; Sheet2 = danh sách ngành hàng, bỏ):
  A Ngày hàng về (yyyy-mm-dd) | B BÊN | C Chuyến ("V65+H6- 7121") | D TRACKING | E kg | F DETAIL | G ngành hàng | H khách hàng.
- File chỉ giữ dữ liệu 2026 (người dùng đã xóa 2024–2025 trên sheet).
- Ô ngày trống hoặc không phải yyyy-mm-dd (vài dòng ghi kiểu Mỹ 10/27/2026) -> ngày sớm nhất của cùng chuyến.
- Ô dính 2 tracking (vd "C12215424515773C12215320891962") -> tách theo mẫu C + 14 số.
- Khớp theo cac_khoa (đúng mã + dạng 420/ZIP), KHÔNG khớp đuôi số / wm.
- Mã về VN nhiều lượt -> lấy lượt mới nhất. Mã vạch FedEx 34 số khớp bằng 12 số cuối (cac_khoa).
Chỉ mục nhớ trong tiến trình, dựng lại khi raw_tab của nguồn VN đổi.
"""
import datetime as dt
import re

from . import xu_ly_jen as xj

_re_iso = re.compile(r"\d{4}-\d{2}-\d{2}")
_re_c14 = re.compile(r"C\d{14}")
_re_duoi_chuyen = re.compile(r"\s*-\s*\d+\s*$")      # " - 7121"

_bo = {"phien_ban": None, "khoa": {}}


def phien_ban(cur):
    cur.execute("""SELECT max(t.cap_nhat_luc), string_agg(DISTINCT n.id::text, ',')
                   FROM nguon n LEFT JOIN raw_tab t ON t.nguon_id = n.id WHERE n.bat AND n.kieu = 'VN'""")
    return cur.fetchone()


def ten_chuyen(s):
    """'V65+H6- 7121' -> 'V65+H6'."""
    return _re_duoi_chuyen.sub("", (s or "").strip())


def _cac_ma(o):
    t = xj.chuan(o[3]) if len(o) > 3 else ""
    if len(t) > 15 and re.fullmatch(r"(?:C\d{14}){2,}", t):
        return _re_c14.findall(t)
    return [o[3]] if t else []


def dung(rows):
    """rows: các ô dòng dữ liệu (đã bỏ tiêu đề). Trả {khóa: (ngày date|None, chuyến hiển thị)} (lượt mới nhất)."""
    ngay_chuyen = {}
    for o in rows:
        if len(o) > 2 and _re_iso.fullmatch(o[0].strip()):
            d = dt.date.fromisoformat(o[0].strip())
            c = ten_chuyen(o[2])
            if c not in ngay_chuyen or d < ngay_chuyen[c]:
                ngay_chuyen[c] = d
    khoa = {}
    for o in rows:
        if len(o) < 4:
            continue
        c = ten_chuyen(o[2])
        a = o[0].strip()
        d = dt.date.fromisoformat(a) if _re_iso.fullmatch(a) else ngay_chuyen.get(c)
        for ma in _cac_ma(o):
            for k in xj.cac_khoa(ma):
                cu = khoa.get(k)
                if cu is None or (d or dt.date.min) >= (cu[0] or dt.date.min):
                    khoa[k] = (d, c, xj.chuan(ma))
    return khoa


def chi_muc(conn):
    """{khóa: (ngày, chuyến)} của mọi nguồn VN đang bật (nhớ lại nếu dữ liệu thô không đổi)."""
    with conn.cursor() as cur:
        pb = phien_ban(cur)
        if _bo["phien_ban"] == pb:
            return _bo["khoa"]
        cur.execute("""SELECT d.tab, d.o FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
                       WHERE n.bat AND n.kieu = 'VN' ORDER BY n.id, d.tab, d.dong""")
        tabs = {}
        for tab, o in cur.fetchall():
            tabs.setdefault(tab, []).append(o)
    rows = []
    for ds in tabs.values():
        dau = next((i for i, o in enumerate(ds[:5]) if len(o) > 3 and "TRACKING" in o[3].upper()), None)
        if dau is not None:
            rows += ds[dau + 1:]
    _bo.update(phien_ban=pb, khoa=dung(rows))
    return _bo["khoa"]


def tim(khoa, *ma):
    """Lượt về VN mới nhất của các mã (cac_khoa). Trả (ngày, chuyến, mã chuẩn trong file VN) hoặc None."""
    thay = [khoa[k] for m in ma if m for k in xj.cac_khoa(m) if k in khoa]
    return max(thay, key=lambda v: v[0] or dt.date.min) if thay else None


def note(v):
    """(ngày, chuyến) -> 'về VN 26/11/2026 – V65+H6'."""
    d, c = v[:2]
    return "về VN" + (f" {d:%d/%m/%Y}" if d else "") + (f" – {c}" if c else "")


def kien_tach(rows, khoa):
    """rows: mọi dòng kiện tách (cach_khop 'tach', bỏ "Tracking đổi của…") của MỘT mã gốc (cùng file).
    Trả {mã kiện chuẩn: (ngày, chuyến, mã VN, nhãn_gốc)}:
    - kiện có mã kiện trong file Hàng về VN -> lượt về đó (nhãn_gốc False);
    - file VN có chính mã gốc: kiện đã lấp bằng nhãn gốc ở tab chuyến (Note NHAN_GOC) lấy lượt về của mã gốc;
      chưa có kiện nào lấp -> mã gốc = 1 kiện: lấp kiện thiếu số nhỏ nhất (mọi dòng "Chưa xếp chuyến",
      chưa có lượt về VN) (nhãn_gốc True)."""
    ra = {}
    for r in rows:
        v = tim(khoa, r["track_dong"])
        if v:
            ra[xj.chuan(r["track_dong"])] = (*v, False)
    g = tim(khoa, rows[0]["tracking"]) if rows else None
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
