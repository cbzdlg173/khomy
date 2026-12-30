"""Tra tracking cho API /api/tra (Apps Script của Sheet "Theo dõi chuyến" gọi vào).

Khớp đúng quy luật bước 2 (xu_ly_jen._tao_bo_khop): bỏ ký tự ẩn, 420+ZIP, wm ngắn, đuôi số.
Nguồn tra, theo thứ tự:
  1. ket_qua của mọi file Jen (cả file đã lưu trữ); khớp ở nhiều file thì lấy file mới nhất (them_luc).
     Mỗi dòng được tra theo cột tracking và track_dong (dòng "Không scan", mã kiện gộp, mảnh tách).
  2. ket_qua của file 7939 (kiểu HANA, xem xu_ly_7939): dòng có chuyến là tab chuyến 7939 -> "Đã lên chuyến 7939 H8
     (30/11/26)" / "Đã lên chuyến 7939 Drop 29/10 180.15 V60". Cũng dùng khi ket_qua Jen chỉ báo "Chưa xếp chuyến".
  3. Dòng 7939 chưa lên chuyến (chưa xếp / đã giao Jen mà Jen chưa scan) -> "Đang ở kho 7939 (scan 24/09)…".
  4. dong_da_xoa: dòng bị xóa khỏi tab chuyến 7939 -> vẫn báo đã lên chuyến 7939; khác thì ghi chú "kho đã xóa khỏi tab …".
  5. Vẫn không thấy -> các tab TAB_NONAME (VN, MY, AMAZON CASE, RETURN SENDER, HOLD) của mọi file NONAME đang bật
     (cột B, C), CHỈ khớp đúng mã (cac_khoa, cả 420+ZIP), không khớp đuôi số / wm -> "Ở noname",
     Note "NONAME 2026 – tab RETURN SENDER dòng 12" (số dòng thật trên sheet).
  6. Cuối cùng: mã tra (hoặc tracking / tracking đổi của các dòng tìm được) có trong file "Hàng về VN" (ve_vn, đúng mã,
     không đuôi) -> loai "ve_vn", trạng thái "Đã về VN" (ưu tiên cao nhất); loai cũ giữ ở "loai_kho".
Sửa 30/12/2026 (docs/yeu-cau-7939-tri-va-khop-vn.md): hàng 7939 chưa đóng chuyến ghi trạng thái ở Note
("Còn ở 7939 (scan …)" / "Đã giao Trí 28/12 chiều – Trí chưa scan" / "Trí đã scan"); file VN còn khớp wm và đuôi
2 chiều (Note "khớp đuôi, mã đủ: …", ve_vn.tim_chi_tiet); mã chưa đóng / chưa về VN lệch 1–2 ký tự với mã đã về VN
hoặc đã lên chuyến -> Note "nghi trùng: …" (nghi_trung), không tự khớp.
Chỉ mục giữ trong bộ nhớ, dựng lại khi ket_qua_tong / dữ liệu thô 7939 / NONAME đổi.
"""
import datetime as dt
from collections import Counter
import logging
import re
import time

from . import nghi_trung, ve_vn, xu_ly, xu_ly_7939 as x7, xu_ly_jen as xj

log = logging.getLogger("khomy.tra")
VN = dt.timezone(dt.timedelta(hours=7))
TOI_DA = 2000
TAB_NONAME = xu_ly.TAB_NONAME
COT = ["tracking", "note", "ngay_ve_kho", "tracking_doi", "kho", "chuyen", "ngay_dong",
       "track_dong", "repack1", "repack2", "thung", "noname", "mau", "cach_khop"]


class _H:
    """Một dòng ket_qua dưới dạng 'hàng' cho _tao_bo_khop. phu=True (file 7939): tra cả cột tracking_doi
    (dòng "Không scan" giữ tracking phụ của tab chuyến ở đó)."""
    __slots__ = ("id", "tracking", "khoa", "khoa_doi", "ngay_dt")

    def __init__(self, i, r, phu=False):
        self.id = i
        self.tracking = xj.hien_thi(r["tracking"] or r["track_dong"])
        self.khoa = set()
        for x in (r["tracking"], r["track_dong"]):
            if xj.la_ma(x) or x7.la_ma_7939(x):
                self.khoa |= xj.cac_khoa(x)
        m = _re_tri_scan.search(r["note"] or "")
        if m:                                   # Trí scan mã 6 số, bước 2 đã nối với mã đủ: tra mã 6 số vẫn ra
            self.khoa |= xj.cac_khoa(m.group(1))
        self.khoa_doi = xj.cac_khoa(r["tracking_doi"]) if phu and not r["tracking"] else set()
        self.ngay_dt = None


_bo = {"phien_ban": None}
_re_tri_scan = re.compile(r"Trí scan (\S+)")


def _phien_ban(cur):
    cur.execute("""SELECT (SELECT max(luc) FROM ket_qua_tong),
                          (SELECT count(*) FROM ket_qua_tong),
                          (SELECT max(t.cap_nhat_luc) FROM raw_tab t JOIN nguon n ON n.id = t.nguon_id
                             WHERE n.bat AND n.kieu = 'HANA'),
                          (SELECT string_agg(id::text, ',' ORDER BY id) FROM nguon WHERE bat AND kieu = 'HANA'),
                          (SELECT max(t.cap_nhat_luc) FROM raw_tab t JOIN nguon n ON n.id = t.nguon_id
                             WHERE n.bat AND n.kieu = 'NONAME'),
                          (SELECT string_agg(id::text, ',' ORDER BY id) FROM nguon WHERE bat AND kieu = 'NONAME')""")
    return cur.fetchone()


def _dung(conn):
    """Dựng (hoặc lấy lại) chỉ mục. Trả dict bộ tra."""
    with conn.cursor() as cur:
        pb = _phien_ban(cur)
        if _bo["phien_ban"] == pb:
            return _bo
        t0 = time.time()
        cur.execute("""SELECT k.nguon_id, n.ten AS nguon, n.them_luc, n.kieu, k.stt, """ +
                    ", ".join("k." + c for c in COT) + """, k.ve_kho_ngay, k.dong_ngay
                       FROM ket_qua k JOIN nguon n ON n.id = k.nguon_id
                       WHERE n.kieu IN ('JEN', 'HANA') ORDER BY k.nguon_id, k.stt""")
        cols = [c.name for c in cur.description]
        tat_ca = [dict(zip(cols, r)) for r in cur.fetchall()]
        cur.execute("""SELECT n.ten, d.tab, d.dong, d.o FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
                       WHERE n.bat AND n.kieu = 'NONAME' AND upper(trim(d.tab)) = ANY(%s)
                       ORDER BY n.id, d.tab, d.dong""", (TAB_NONAME,))
        noname = _chi_muc_noname(cur.fetchall())
    dong = [r for r in tat_ca if r["kieu"] == "JEN"]
    dong_h = [r for r in tat_ca if r["kieu"] == "HANA"]
    tabs_hana = xu_ly._hana(conn)
    tab_ch = {t.split(" | ", 1)[1].strip() for t, rows in tabs_hana.items() if x7.la_tab_chuyen(rows)}
    kien_goc = {}           # (file, đuôi gốc "662210") -> các mã kiện "-n" (cả kiện Không scan / không có tracking gốc)
    for r in dong:
        m = xj._re_manh.fullmatch(xj.chuan(r["track_dong"]))
        if m and not r["note"].startswith(DOI):
            kien_goc.setdefault((r["nguon_id"], m.group(1)), set()).add(m.group(0))
    so_kien = {k: len(v) for k, v in kien_goc.items()}
    nhom_tach = {}          # (file, tracking gốc chuẩn) -> mọi dòng kiện tách (để xét kiện về VN / lấp nhãn gốc)
    for r in dong:
        if r["cach_khop"] == "tach" and not r["note"].startswith(DOI):
            nhom_tach.setdefault((r["nguon_id"], xj.chuan(r["tracking"])), []).append(r)
    _bo.update(phien_ban=pb, dong=dong, so_kien=so_kien, nhom_tach=nhom_tach, khop=xj._tao_bo_khop([_H(i, r) for i, r in enumerate(dong)]),
               dong_h=dong_h, khop_h=xj._tao_bo_khop([_H(i, r, True) for i, r in enumerate(dong_h)]),
               tab_ch=tab_ch, noname=noname, tab_hana={t.split(" | ", 1)[1].strip() for t in tabs_hana},
               cap_nhat_luc=pb[0])
    log.info("Dựng chỉ mục tra: %d dòng ket_qua Jen, %d dòng ket_qua 7939 (%d tab chuyến), %d khóa noname | %.1fs",
             len(dong), len(dong_h), len(tab_ch), len(noname), time.time() - t0)
    return _bo


def _chi_muc_noname(rows):
    """rows: (tên file, tab, số dòng thật, ô) các tab noname -> {khóa: [(tên, tab, dòng, ô)]}.
    Khóa = cac_khoa của cột B và C (đúng mã, cả 420+ZIP); không dựng khóa đuôi số / wm."""
    nn = {}
    for ten, tab, dong, o in rows:
        for c in o[1:3]:
            if xj.la_ma(c):
                for k in xj.cac_khoa(c):
                    ds = nn.setdefault(k, [])
                    if not ds or ds[-1][:3] != (ten, tab, dong):
                        ds.append((ten, tab, dong, o))
    return nn


def _tim_noname(x, bo):
    """Mã vẫn "Không tìm thấy" -> tra đúng mã trong các tab noname (VN trước, rồi MY, …)."""
    thay, da = [], set()
    for k in xj.cac_khoa(x["ma"]):
        for t in bo["noname"].get(k, ()):
            if t[:3] not in da:
                da.add(t[:3])
                thay.append(t)
    if not thay:
        return
    thay.sort(key=lambda t: (t[0], TAB_NONAME.index(t[1].strip().upper()), t[2]))
    cho = [f"{ten} – tab {tab.strip()} dòng {dong}" for ten, tab, dong, _ in thay]
    x["trang_thai"] = x["trang_thai"].replace("Không tìm thấy", "Ở noname – " + "; ".join(cho), 1)
    x["loai"], x["nguon"] = "noname", thay[0][0]
    g = lambda o, j: o[j] if j < len(o) else ""
    x["dong"] = [{c: "" for c in COT} | {
        "tracking": xj.hien_thi(g(o, 1)), "tracking_doi": xj.hien_thi(g(o, 2)) if xj.la_ma(g(o, 2)) else "",
        "note": c, "ngay_ve_kho": g(o, 0).strip(), "kho": "Noname", "mau": "noname", "nguon": ten}
        for (ten, _, _, o), c in zip(thay, cho)]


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


DOI = "Tracking đổi của "


def _kien(rows, ma, bo):
    """Tra đúng mã kiện tách (vd 662209-3): [(số kiện, tổng kiện, tracking gốc)]; tra mã khác -> []."""
    chinh = [r for r in rows if not r["note"].startswith(DOI)]
    k_ma = xj.cac_khoa(ma)
    kien = [r for r in chinh if r["cach_khop"] == "tach" and xj.cac_khoa(r["track_dong"]) & k_ma]
    if not kien or len(kien) != len(chinh):
        return []
    ra = []
    for r in kien:
        m = xj._re_manh.fullmatch(xj.chuan(r["track_dong"]))
        ra.append((m.group(2) if m else "?", bo["so_kien"].get((r["nguon_id"], m.group(1) if m else ""), "?"),
                   r["tracking"]))
    return ra


def _dong_ra(r):
    return {c: r[c] for c in COT} | {"nguon": r["nguon"], "ve_kho_ngay": r["ve_kho_ngay"], "_nid": r["nguon_id"]}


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
        kh = [bo["dong_h"][h.id] for h, _ in bo["khop_h"](ma)]
        ch = [r for r in kh if r["chuyen"].strip() in bo["tab_ch"]]
        if ch and (not khop or all(bo["dong"][h.id]["chuyen"] == xj.CHUA_XEP for h, _ in khop)):
            _len_chuyen_7939(x, ch)
        elif khop:
            theo_file = {}
            for h, _ in khop:
                r = bo["dong"][h.id]
                theo_file.setdefault(r["nguon_id"], []).append(r)
            files = sorted(theo_file.values(), key=lambda rs: (rs[0]["them_luc"], rs[0]["nguon_id"]), reverse=True)
            rows = sorted(files[0], key=lambda r: r["stt"])
            x["trang_thai"], x["loai"] = trang_thai(rows, hom_nay)
            x["nguon"] = rows[0]["nguon"]
            x["cung_co_o"] = [rs[0]["nguon"] for rs in files[1:]]
            x["_kien"] = _kien(rows, ma, bo)
            x["dong"] = [_dong_ra(r) for r in rows]
        else:
            da_jen = [r for r in kh if r["chuyen"] != xj.CHUA_XEP and not r["chuyen"].startswith(x7.GIAO_JEN)]
            if da_jen:                             # khớp ở 7939, đã lên chuyến Jen (Jen không khớp được mã này)
                x["trang_thai"], x["loai"] = trang_thai(da_jen, hom_nay)
                x["nguon"] = da_jen[0]["nguon"]
                x["dong"] = [_dong_ra(r) for r in da_jen]
            elif kh:
                _o_kho_7939(x, kh)
                can_xoa.append(x)
            else:
                x["trang_thai"], x["loai"] = "Không tìm thấy", "khong_thay"
                can_xoa.append(x)
        nho[ma] = x
        kq.append(x)
    if can_xoa:
        _ghi_chu_da_xoa(conn, can_xoa, bo)
        for x in can_xoa:
            if x["loai"] == "khong_thay":
                _tim_noname(x, bo)
    vn = ve_vn.chi_muc(conn)
    kv_nhom = {}
    for x in nho.values():
        if xj.chuan(x["ma"]):
            # từng kiện tách: mã kiện (track_dong) có trong file Hàng về VN -> kiện đó đã về VN
            # từng kiện tách: mã kiện có trong file Hàng về VN, hoặc kiện đi bằng nhãn tracking gốc (ve_vn.kien_tach)
            tach = [r for r in x["dong"] if r["cach_khop"] == "tach" and not r["note"].startswith(DOI)]
            for r in tach:
                g = (r.get("_nid"), xj.chuan(r["tracking"]))
                if g not in kv_nhom:
                    kv_nhom[g] = ve_vn.kien_tach(bo["nhom_tach"].get(g, []), vn)
                kv = kv_nhom[g].get(xj.chuan(r["track_dong"]))
                if kv:
                    r["ve_vn"] = kv
            tat_ca = (max((r["ve_vn"] for r in tach), key=lambda t: t[0] or dt.date.min)
                      if tach and all(r.get("ve_vn") for r in tach) else None)
            cach, ma_ta = "", ""
            if tach:            # mã gốc / mã kiện: theo từng kiện (mã gốc trong file VN chỉ tính là 1 kiện)
                v = (ve_vn.tim(vn, x["ma"], duoi=False) if x.get("_kien") else None) or tat_ca
            else:
                cac = [m for r in x["dong"] for m in (r["tracking"], r["tracking_doi"])]
                cac += [r["track_dong"] for r in x["dong"] if r["cach_khop"] != "gop" and r["track_dong"]]
                v, cach, ma_ta = ve_vn.tim_chi_tiet(vn, x["ma"], *cac, ngay_scan=_ngay_scan(x))
            if v:
                x["_cach_vn"] = ve_vn.note_cach(v, cach, ma_ta)
                x["ve_vn"] = {"ngay": v[0], "chuyen": v[1], "ma": v[2]}
                x["loai_kho"], x["loai"] = x["loai"], "ve_vn"
                x["trang_thai"] = "Đã " + ve_vn.note(v) + (f"; kho: {x['trang_thai']}" if x["trang_thai"] else "")
    nt = None
    for x in nho.values():               # nghi trùng: mã chưa đóng / chưa về VN lệch 1–2 ký tự
        if xj.chuan(x["ma"]) and x["loai"] in ("chua_xep", "hana", "khong_thay", "noname"):
            nt = nt or nghi_trung.chi_muc(conn)
            x["_nghi"] = nghi_trung.note(nt.tim(x["ma"], *[r["tracking"] for r in x["dong"]]))
    for x in nho.values():
        x["hien_thi"] = hien_thi(x, hom_nay)
        x.pop("_them", None)
        x.pop("_kien", None)
        x.pop("_cach_vn", None)
        x.pop("_nghi", None)
        for r in x["dong"]:                    # kiện tách đã về VN: trả API dạng dict như x["ve_vn"]
            r.pop("_nid", None)
            if isinstance(r.get("ve_vn"), tuple):
                d, c, m, nhan = r["ve_vn"]
                r["ve_vn"] = {"ngay": d, "chuyen": c, "ma": m, "nhan_goc": nhan}
    return {"cap_nhat_luc": bo["cap_nhat_luc"], "so_ma": len(kq), "ket_qua": kq}


def _ngay_scan(x):
    """Ngày scan sớm nhất (date) của các dòng tìm được – để xét khớp đuôi 6–7 số với file VN."""
    ds = [r.get("ve_kho_ngay") or (xj.doc_ngay(r["ngay_ve_kho"]) or None) for r in x["dong"]]
    ds = [d.date() if isinstance(d, dt.datetime) else d for d in ds if d]
    return min(ds) if ds else None


def _len_chuyen_7939(x, ds):
    """ds: các dòng ket_qua file 7939 khớp mã, chuyến là tab chuyến 7939.
    Mã scan nhiều lượt: mỗi dòng chuyến chỉ giữ một lần (lượt scan sớm nhất, ds đã theo stt)."""
    gom = {}
    for r in ds:
        gom.setdefault((r["chuyen"], r["ngay_dong"], r["track_dong"], r["thung"], r["note"]), r)
    ds = list(gom.values())
    x["trang_thai"] = "Đã lên chuyến " + ", ".join(_duy_nhat(x7.ten_chuyen(r["chuyen"]) for r in ds))
    x["loai"], x["nguon"] = "da_dong", "Kho 7939 (chuyến)"
    x["dong"] = [{c: "" for c in COT} | {
        "tracking": r["tracking"] or r["track_dong"],
        "note": r["note"] if r["note"].startswith("Tracking đổi của ") else NOTE_CHUYEN_7939,
        "ngay_ve_kho": r["ngay_ve_kho"], "tracking_doi": r["tracking_doi"], "kho": r["kho"] or x7.KHO,
        "chuyen": r["chuyen"], "ngay_dong": r["ngay_dong"], "track_dong": r["track_dong"], "thung": r["thung"],
        "mau": "xanh", "nguon": "Kho 7939 (chuyến)", "hana_chuyen": True} for r in ds]


def _o_kho_7939(x, ds):
    """ds: các dòng ket_qua 7939 khớp mã, chưa lên chuyến (chưa xếp / đã giao Jen mà Jen chưa scan)."""
    xa = dt.datetime(9999, 1, 1)
    r = min(ds, key=lambda r: xj.doc_ngay(r["ngay_ve_kho"]) or xa)
    g = next((g for g in ds if g["kho"] == x7.KHO_GIAO_JEN and g["ngay_dong"]), None)
    j = next((j for j in ds if j["note"].startswith(xj.TRI_DA_SCAN)), None)
    x["loai"], x["nguon"] = "hana", "Kho 7939 (SCAN)"
    if g:          # đã quét Scan Giao Tri (giao Trí) mà Trí chưa scan: hàng không còn ở 7939 (chốt 05/12, 30/12/2026)
        x["trang_thai"] = f"{g['chuyen']} – {x7.TRI_CHUA_SCAN}, chưa đóng chuyến"
        x["dong"] = [{c: "" for c in COT} | {
            "tracking": r["tracking"], "note": g["note"].replace("; ", "\n"),
            "ngay_ve_kho": r["ngay_ve_kho"], "tracking_doi": r["tracking_doi"], "kho": g["kho"], "chuyen": xj.CHUA_XEP,
            "mau": "hana", "nguon": "Kho 7939 (SCAN)", "ve_kho_ngay": g["dong_ngay"]}]   # tồn tính từ ngày giao
        return
    if j:          # Trí đã scan (dòng Trí không khớp được mã): ghi theo dòng 7939
        x["trang_thai"] = f"{xj.TRI_DA_SCAN}, chưa đóng chuyến"
        note = j["note"].replace("; ", "\n")
    else:
        note = f"{x7.CON_O_7939} (scan {_ngay_ngan(r['ngay_ve_kho'])})"
        x["trang_thai"] = note + ", chưa đóng chuyến"
        if any(x7.KHONG_SCAN_NHAN in d["note"] for d in ds):
            note += "\n" + x7.KHONG_SCAN_NHAN
    d = xj.doc_ngay(r["ngay_ve_kho"])
    x["dong"] = [{c: "" for c in COT} | {
        "tracking": r["tracking"], "note": note,
        "ngay_ve_kho": r["ngay_ve_kho"], "tracking_doi": r["tracking_doi"], "kho": r["kho"], "chuyen": xj.CHUA_XEP,
        "mau": "hana", "nguon": "Kho 7939 (SCAN)", "ve_kho_ngay": d.date() if d else None}]


def _la_dong_chuyen_hana(bo, tab, o):
    """Dòng đã xóa thuộc tab chuyến 7939? Tab còn trong file: theo hàng tiêu đề (bo["tab_ch"]).
    Tab đã đổi tên / xóa (không còn tiêu đề để xem): dòng có dạng [ngày đóng, tracking, …] và tab không phải SCAN."""
    tab = tab.strip()
    if tab in bo["tab_hana"]:
        return tab in bo["tab_ch"]
    return "SCAN" not in tab.upper() and len(o) > 1 and xj.la_ma(o[1]) and (not o[0].strip() or bool(xj.doc_ngay(o[0])))


def _ghi_chu_da_xoa(conn, ds, bo):
    """Mã không tìm thấy / đang ở kho 7939 mà từng có trong dong_da_xoa:
    - dòng bị xóa khỏi tab chuyến 7939 -> "Đã lên chuyến 7939 H8 (30/11/26) (kho đã xóa dòng ngày …)";
    - còn lại -> thêm "(kho đã xóa khỏi tab X ngày …)" (chỉ cho mã không tìm thấy)."""
    khoa = {}
    for x in ds:
        for k in xj.cac_khoa(x["ma"]) | {xj.hien_thi(x["ma"]).upper()}:
            khoa.setdefault(k, []).append(x)
    with conn.cursor() as cur:
        cur.execute("""SELECT x.nguon_ten, x.tab, x.ma, x.xoa_luc, n.kieu, x.o FROM dong_da_xoa x
                       LEFT JOIN nguon n ON n.id = x.nguon_id
                       WHERE x.ma && %s::text[] ORDER BY x.xoa_luc DESC""", (list(khoa),))
        ds_xoa = [(*r[:4], r[4] == "HANA" and _la_dong_chuyen_hana(bo, r[1], r[5])) for r in cur.fetchall()]
        ds_xoa.sort(key=lambda r: not r[4])          # dòng chuyến 7939 trước (sort giữ thứ tự xoa_luc mới trước)
        for nguon_ten, tab, ma, xoa_luc, mh in ds_xoa:
            ngay = f"{xoa_luc.astimezone(VN):%d/%m/%Y}"
            for m in ma:
                for x in khoa.get(m, ()):
                    if "đã xóa" in x["trang_thai"]:
                        continue
                    if mh:
                        x["trang_thai"] = (f"Đã lên chuyến {x7.ten_chuyen(tab)}"
                                           f" (kho đã xóa dòng ngày {ngay})")
                        x["loai"] = "da_dong"
                        if not x["dong"]:
                            x["dong"] = [{c: "" for c in COT} | {"tracking": xj.hien_thi(x["ma"]), "kho": x7.KHO,
                                                                  "nguon": nguon_ten}]
                        for r in x["dong"]:
                            r.update(chuyen=tab, mau="xanh", hana_chuyen=True)
                        x.setdefault("_them", []).append(f"kho đã xóa dòng ngày {ngay} (tab {tab})")
                    elif x["loai"] == "khong_thay":
                        x["trang_thai"] += f" (kho đã xóa khỏi tab {tab} – {nguon_ten} ngày {ngay})"
                        x.setdefault("_them", []).append(f"kho đã xóa ngày {ngay} (tab {tab} – {nguon_ten})")


# ---------------- hiển thị cho tab "Tra" (Sheet Theo dõi chuyến) ----------------
TOM_TAT = {"da_dong": "Đã đóng chuyến", "chua_xep": "Chưa xếp chuyến", "khong_thay": "Không tìm thấy",
           "noname": "Ở noname", "ve_vn": "Đã về VN"}
COT_HIEN = ["ngay_ve_kho", "kho", "chuyen", "ngay_dong", "track_dong", "repack1", "thung"]
CHUA_SCAN_CHUYEN = "kho chưa scan chuyến"
NOTE_CHUYEN_7939 = "Chuyến 7939"
_NOTE_DA_XU_LY = ("Tách", "Gộp", "wm", "Không scan", NOTE_CHUYEN_7939, "Tracking đổi của")


def _scan_nham(tach):
    """Kiện tách bị scan trùng trong tab chuyến mà có kiện cùng mã gốc không được scan ->
    "23931-1 scan 2 lần, 23931-2 không scan – có thể kho scan nhầm"."""
    len_ = Counter(xj.hien_thi(r["track_dong"]) for r in tach if r["chuyen"] != xj.CHUA_XEP)
    trung = [f"{k} scan {n} lần" for k, n in len_.items() if n > 1]
    thieu = _duy_nhat(f"{xj.hien_thi(r['track_dong'])} không scan" for r in tach if r["chuyen"] == xj.CHUA_XEP)
    return ", ".join(trung + thieu) + " – có thể kho scan nhầm" if trung and thieu else ""


def _fedex_day_du(trk, ma):
    """Đang tra bằng 12 số FedEx và trk là mã vạch 34 số chứa nó -> Note hiện thêm mã 34 số."""
    k = xj.chuan(trk)
    return xj.la_fedex34(k) and k[-12:] == xj.chuan(ma)


def hien_thi(x, hom_nay):
    """Các cột của tab Tra: trang_thai chỉ 5 giá trị (Đã về VN / Đã đóng / Chưa xếp / Ở noname / Không tìm thấy),
    note = mọi chi tiết (mỗi ý một dòng; đã về VN: "về VN 26/11/2026 – V65+H6" đầu tiên),
    các cột còn lại nối các dòng bằng xuống dòng (dòng trùng chỉ 1 lần)."""
    ma, rows = x["ma"], x["dong"]
    if not xj.chuan(ma):
        return {"trang_thai": "", "mau": "", "note": "", **{c: "" for c in COT_HIEN}}
    loai = x.get("loai_kho", x["loai"])
    if loai in ("khong_thay", "noname"):
        tt = loai
    elif loai == "hana" or any(r["chuyen"] == xj.CHUA_XEP and not r.get("ve_vn") for r in rows):
        tt = "chua_xep"
    else:
        tt = "da_dong"
    k_ma = xj.cac_khoa(ma)
    kien = x.get("_kien") or []
    note = []
    if x.get("ve_vn"):
        note.append(ve_vn.note((x["ve_vn"]["ngay"], x["ve_vn"]["chuyen"], x["ve_vn"].get("ma", ""))))
        if x.get("_cach_vn"):
            note.append(x["_cach_vn"])          # khớp wm / đuôi với file VN
        if _fedex_day_du(x["ve_vn"].get("ma", ""), ma):
            note.append(x["ve_vn"]["ma"])          # tra 12 số FedEx, file VN ghi mã vạch 34 số
        if tt in ("chua_xep", "khong_thay", "noname") or (kien and any(r["chuyen"] == xj.CHUA_XEP for r in rows)):
            note.append(CHUA_SCAN_CHUYEN)
        tt = "ve_vn"
    note += [f"kiện {n}/{tong} của {goc}" if goc else f"kiện {n}/{tong}, không có tracking gốc trong kho"
            for n, tong, goc in kien]                                   # tra đúng mã kiện tách
    for r in rows:
        # mã cặp: tra mã chính -> mã đổi / tracking phụ; tra mã đổi -> mã chính
        cap = []
        if r["note"].startswith("Tracking đổi của "):
            cap.append(r["note"][len("Tracking đổi của "):])
        if r["tracking_doi"]:
            cap.append(r["tracking_doi"])
        if r["tracking"] and not (xj.cac_khoa(r["tracking"]) & k_ma) and not kien:
            cap.append(r["tracking"])            # tra bằng đuôi / wm / thiếu 420 -> hiện mã đầy đủ
        note += [c for c in cap if not (xj.cac_khoa(c) & k_ma)]
        if _fedex_day_du(r["tracking"], ma):
            note.append(r["tracking"])          # tra 12 số FedEx khớp mã vạch 34 số -> vẫn hiện mã đầy đủ
    tach = [r for r in rows if r["cach_khop"] == "tach" and not r["note"].startswith("Tracking đổi của ")]
    if tach and not kien:
        chua = _duy_nhat(r["track_dong"] for r in tach if r["chuyen"] == xj.CHUA_XEP and not r.get("ve_vn"))
        so = len({xj.chuan(r["track_dong"]) for r in tach})          # kiện ở 2 dòng chuyến vẫn tính 1
        note.append(f"tách {so} kiện" +
                    (f" – còn {len(chua)} kiện chưa xếp ({', '.join(chua)})" if chua else ""))
        for r in tach:                           # kiện kho chưa scan chuyến nhưng đã về VN
            if r["chuyen"] == xj.CHUA_XEP and r.get("ve_vn"):
                note.append(f"{r['track_dong']} {ve_vn.note(r['ve_vn'])} (kho chưa scan chuyến" +
                            (", đi bằng nhãn tracking gốc)" if r["ve_vn"][3] else ")"))
            elif r["note"] == xj.NHAN_GOC:
                note.append(f"{r['track_dong']} đi bằng nhãn tracking gốc ({r['chuyen']}"
                            + (f" thùng {r['thung']}" if r["thung"] else "") + ")")
        canh_bao = _scan_nham(tach)
        if canh_bao:
            note.append(canh_bao)
    elif len(rows) > 1:                          # vd cùng mã scan ở 2 kho: một kiện đã đi, một kiện còn
        con = sum(1 for r in rows if r["chuyen"] == xj.CHUA_XEP and not r.get("ve_vn"))
        if 0 < con < len(rows):
            note.append(f"{len(rows)} kiện – còn {con} kiện chưa xếp")
    for r in rows:
        if kien and (r["note"] == xj.NHAN_GOC or (isinstance(r.get("ve_vn"), tuple) and r["ve_vn"][3])):
            note.append("đi bằng nhãn tracking gốc")
        if r["cach_khop"] == "gop":
            note.append(f"gộp kiện {r['track_dong']}" if r["track_dong"] else "gộp")
        elif r["cach_khop"] == "wm":
            note.append("wm")
        if r["note"] == xj.KHONG_SCAN:
            note.append("Không scan")
        elif r["note"] and r["note"] != xj.NOTE_7939_JEN and not r["note"].startswith(_NOTE_DA_XU_LY):
            n = r["note"]
            if x.get("ve_vn") and n.startswith(x7.CON_O_7939):     # đã về VN: không ghi "Còn ở 7939"
                n = n.replace(f"{x7.CON_O_7939} (scan ", "7939 scan ", 1).replace(")", "", 1)
            note.append(n)                       # vd "7939 chuyển sang 03/12"
        if r["chuyen"] == xj.CHUA_XEP and r.get("ve_kho_ngay") and not r.get("ve_vn") and not x.get("ve_vn"):
            note.append(f"tồn {(hom_nay - r['ve_kho_ngay']).days} ngày")
    note += x.get("_them", [])
    if x.get("_nghi") and tt != "ve_vn":
        note.append(x["_nghi"])
    note += [f"cũng có ở {n}" for n in x["cung_co_o"]]

    bang = []
    for r in rows:
        h = {c: r.get(c, "") or "" for c in COT_HIEN}
        if r.get("hana_chuyen"):
            h["chuyen"] = x7.ten_chuyen(r["chuyen"])
        if h not in bang:
            bang.append(h)
    ra = {"trang_thai": TOM_TAT[tt], "mau": tt, "note": "\n".join(_duy_nhat(note))}
    for c in COT_HIEN:
        gt = [h[c] for h in bang]
        # cả cột giống nhau (vd tách 3 kiện cùng ngày về kho, cùng chuyến) -> hiện 1 lần; khác nhau -> mỗi dòng một giá trị
        ra[c] = "" if not any(gt) else gt[0] if len(set(gt)) == 1 else "\n".join(gt)
    return ra
