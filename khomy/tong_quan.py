"""Bước 3 – Tổng quan: các dòng scan theo ngày của từng nguồn, đọc thẳng từ raw_dong.

Mỗi dòng = {"luc": datetime (để sắp/nhóm ngày), "ngay": chữ như trong sheet, "tracking", "phu", "sheet"}.
- HANA:   tab có chữ SCAN (SCAN DAILY 1–6, Scan Giao Tri), khối 4 cột [ngày giờ, tracking, tracking phụ, ghi chú].
          Không gộp: mã scan ở cả SCAN DAILY và Scan Giao Tri thì ra 2 dòng (khác Sheet).
- JEN:    tab kho (không REPACK, không tab chuyến), khối 3 cột [ngày, tracking, tracking đổi].
- NONAME: tab VN, cột 0 ngày, cột 1 tracking, cột 2 mã thứ 2 nếu có.
Ngày sau hôm nay + 1 (gõ nhầm năm) bị bỏ để không kéo lệch "ngày mới nhất".
"""
import datetime as dt

from .xu_ly_jen import cac_khoa, chuan, doc_ngay, hien_thi, la_ma, phan_loai_tab

VN = dt.timezone(dt.timedelta(hours=7))
_cache = {}          # nguon_id -> (khóa phiên bản, danh sách dòng)


def _dong(luc, ngay, trk, phu, sheet):
    if not la_ma(phu) or cac_khoa(phu) & cac_khoa(trk):
        phu = ""
    return {"luc": luc, "ngay": hien_thi(ngay), "tracking": hien_thi(trk), "phu": hien_thi(phu), "sheet": sheet.strip()}


def _hana(tabs):
    ra = []
    for ten, rows in tabs.items():
        if "SCAN" not in ten.upper():
            continue
        dau = rows[0] if rows else []
        khoi = [i for i, c in enumerate(dau) if c.strip().lower().startswith("ngày giờ")] or [0]
        for o in rows:
            for b in khoi:
                ngay, trk = (o[b] if b < len(o) else ""), (o[b + 1] if b + 1 < len(o) else "")
                luc = doc_ngay(ngay)
                if luc and la_ma(trk):
                    ra.append(_dong(luc, ngay, trk, o[b + 2] if b + 2 < len(o) else "", ten))
    return ra


def _jen(tabs):
    ra = []
    tab_kho, _, _ = phan_loai_tab(tabs)
    for ten in tab_kho:
        for o in tabs[ten]:
            for b in range(0, len(o), 3):
                ngay, trk = o[b], (o[b + 1] if b + 1 < len(o) else "")
                doi = o[b + 2] if b + 2 < len(o) else ""
                if not la_ma(trk) and la_ma(doi):     # giống bước 2: tracking trống, mã ở cột 3
                    trk, doi = doi, ""
                luc = doc_ngay(ngay)
                if luc and la_ma(trk):
                    ra.append(_dong(luc, ngay, trk, doi, ten))
    return ra


def _noname(tabs):
    ra = []
    for ten, rows in tabs.items():
        if ten.strip().upper() != "VN":
            continue
        for o in rows:
            ngay, trk = (o[0] if o else ""), (o[1] if len(o) > 1 else "")
            luc = doc_ngay(ngay)
            if luc and la_ma(trk):
                ra.append(_dong(luc, ngay, trk, o[2] if len(o) > 2 else "", ten))
    return ra


TACH = {"HANA": _hana, "JEN": _jen, "NONAME": _noname}


def tach(kieu, tabs):
    """tabs: {tên tab: [mảng ô]}. Trả các dòng scan đã sắp theo giờ."""
    f = TACH.get(kieu)
    if not f:
        return []
    han = dt.datetime.now(VN).replace(tzinfo=None) + dt.timedelta(days=1)
    ra = [d for d in f(tabs) if d["luc"] <= han]
    ra.sort(key=lambda d: (d["luc"], d["sheet"]))
    return ra


def dong_scan(conn, nguon_id, kieu):
    """Các dòng scan của một nguồn; tính lại chỉ khi dữ liệu thô của nguồn đổi."""
    with conn.cursor() as cur:
        cur.execute("SELECT max(cap_nhat_luc), count(*), sum(so_dong) FROM raw_tab WHERE nguon_id = %s", (nguon_id,))
        phien_ban = cur.fetchone()
        c = _cache.get(nguon_id)
        if c and c[0] == phien_ban:
            return c[1]
        tabs = {}
        cur.execute("SELECT tab, o FROM raw_dong WHERE nguon_id = %s ORDER BY tab, dong", (nguon_id,))
        for tab, o in cur.fetchall():
            tabs.setdefault(tab, []).append(o)
    ra = tach(kieu, tabs)
    _cache[nguon_id] = (phien_ban, ra)
    return ra


def theo_ngay(dong):
    """[{ngay: date, n: số mã khác nhau}] ngày mới nhất trước."""
    ma = {}
    for d in dong:
        ma.setdefault(d["luc"].date(), set()).add(chuan(d["tracking"]))
    return [{"ngay": k, "n": len(v)} for k, v in sorted(ma.items(), reverse=True)]
