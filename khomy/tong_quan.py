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


# ---------------- Tracking chưa đóng chuyến (bảng Tổng quan + tab "Chưa xếp chuyến" của Sheet Theo dõi chuyến) ----------------
def chua_dong(conn, hom_nay=None):
    """Dòng chưa đóng chuyến của mọi nguồn JEN và 7939 (HANA) đang bật, tồn lâu nhất lên đầu.
    Trả (chưa về VN, đã về VN): mã có trong file "Hàng về VN" (ve_vn, đúng mã) tách sang danh sách thứ hai.
    Gồm cả hàng 7939 đã giao Jen mà Jen chưa scan (Kho "7939 → Jen"): tồn tính từ ngày giao (cột ngày đóng).
    Dòng không có NgayVeKho (vd kiện tách chưa có tracking gốc): tồn tính từ giờ repack 1 (nếu có).
    Mỗi dòng: tracking, tracking_doi, track_dong, ngay_ve_kho, ve_kho_ngay (date), kho, so_ngay_ton, note, repack1,
    nguon, kieu, giao (ngày giao Jen, chữ), [ngay_ve_vn, chuyen_vn]."""
    from . import ve_vn
    from .xu_ly_7939 import KHO_GIAO_JEN
    with conn.cursor() as cur:
        cur.execute("""SELECT k.tracking, k.tracking_doi, k.track_dong, k.ngay_ve_kho, k.ve_kho_ngay, k.kho,
                              CASE WHEN k.kho = %s THEN k.dong_ngay ELSE k.ve_kho_ngay END AS tu_ngay,
                              CASE WHEN k.kho = %s THEN k.ngay_dong ELSE '' END AS giao,
                              k.note, k.repack1, k.cach_khop, k.nguon_id, n.ten AS nguon, n.kieu
                       FROM ket_qua k JOIN nguon n ON n.id = k.nguon_id
                       WHERE n.bat AND n.kieu IN ('JEN', 'HANA')
                         AND (k.chuyen = 'Chưa xếp chuyến' OR k.kho = %s)
                         AND k.note NOT LIKE 'Tracking đổi của%%'
                       ORDER BY n.kieu <> 'JEN', k.nguon_id, k.stt""", (KHO_GIAO_JEN, KHO_GIAO_JEN, KHO_GIAO_JEN))
        cols = [c.name for c in cur.description]
        ds = [dict(zip(cols, r)) for r in cur.fetchall()]
        cur.execute("""SELECT nguon_id, tracking, track_dong, chuyen, note FROM ket_qua
                       WHERE cach_khop = 'tach' AND note NOT LIKE 'Tracking đổi của%%' ORDER BY nguon_id, stt""")
        nhom_tach = {}
        for nid, t, td, ch, note in cur.fetchall():
            nhom_tach.setdefault((nid, chuan(t)), []).append({"tracking": t, "track_dong": td, "chuyen": ch, "note": note})
    vn = ve_vn.chi_muc(conn)
    kv_nhom = {}
    hom_nay = hom_nay or dt.datetime.now(VN).date()
    for r in ds:
        tu = r.pop("tu_ngay")
        if tu is None and r["repack1"]:
            d = doc_ngay(r["repack1"])
            tu = d.date() if d else None
        r["_tu"] = tu
        r["so_ngay_ton"] = (hom_nay - tu).days if tu else None
    ds.sort(key=lambda r: (r["_tu"] is None, r["_tu"] or hom_nay))  # sort ổn định: giữ thứ tự nguồn/stt
    chua, da = [], []
    for r in ds:
        if r["cach_khop"] == "tach" and r["tracking"]:
            # kiện tách: theo từng kiện (mã kiện trong file VN, hoặc mã gốc trong file VN lấp 1 kiện thiếu – ve_vn.kien_tach)
            g = (r["nguon_id"], chuan(r["tracking"]))
            if g not in kv_nhom:
                kv_nhom[g] = ve_vn.kien_tach(nhom_tach.get(g, []), vn)
            v = kv_nhom[g].get(chuan(r["track_dong"]))
        else:
            v = ve_vn.tim(vn, r["tracking"], r["tracking_doi"], "" if r["tracking"] else r["track_dong"],
                          ngay_scan=r["ve_kho_ngay"])
        if v:
            da.append(r | {"ngay_ve_vn": f"{v[0]:%d/%m/%Y}" if v[0] else "", "chuyen_vn": v[1]})
        else:
            chua.append(r)
    return chua, da
