"""Tra tracking cho API /api/tra (Apps Script của Sheet "Theo dõi chuyến" gọi vào).

Khớp đúng quy luật bước 2 (xu_ly_jen._tao_bo_khop): bỏ ký tự ẩn, 420+ZIP, wm ngắn, đuôi số.
Nguồn tra, theo thứ tự:
  1. ket_qua của mọi file Jen (cả file đã lưu trữ); khớp ở nhiều file thì lấy file mới nhất (them_luc).
     Mỗi dòng được tra theo cột tracking và track_dong (dòng "Không scan", mã kiện gộp, mảnh tách).
  2. Tab chuyến riêng của Hana = tab có hàng tiêu đề "Ngày đóng chuyến | Trackings …" (không dựa vào tên tab;
     vd H8 30/11/26 - 518.2, ĐÓNG CHUYẾN 01, Drop 29/10 180.15 V60) -> "Đã lên chuyến Hana H8 (30/11/26)" /
     "Đã lên chuyến Hana Drop 29/10 180.15 V60".
     Cũng dùng khi ket_qua chỉ báo "Chưa xếp chuyến".
  3. Tab SCAN thô của file Hana đang bật (hàng ở Hana chưa lên chuyến nào).
  4. dong_da_xoa: dòng bị xóa khỏi tab chuyến Hana -> vẫn báo đã lên chuyến Hana; khác thì ghi chú "kho đã xóa khỏi tab …".
  5. Vẫn không thấy -> các tab TAB_NONAME (VN, MY, AMAZON CASE, RETURN SENDER, HOLD) của mọi file NONAME đang bật
     (cột B, C), CHỈ khớp đúng mã (cac_khoa, cả 420+ZIP), không khớp đuôi số / wm -> "Ở noname",
     Note "NONAME 2026 – tab RETURN SENDER dòng 12" (số dòng thật trên sheet).
Chỉ mục giữ trong bộ nhớ, dựng lại khi ket_qua_tong / dữ liệu thô Hana đổi.
"""
import datetime as dt
import logging
import re
import time

from . import xu_ly, xu_ly_jen as xj

log = logging.getLogger("khomy.tra")
VN = dt.timezone(dt.timedelta(hours=7))
TOI_DA = 2000
_re_tab_h = re.compile(r"\s*(H\d+)\b\s*(\d{1,2}/\d{1,2}/\d{2,4})?", re.I)
_re_thung = re.compile(r"TH[UÙ]NG\s*(\d+)", re.I)
# Tab noname được tra (đã kiểm bố cục 05/12/2026: A ngày giờ, B mã, C mã phụ; HOLD có dòng chỉ có mã ở C).
# Tab mới thêm vào file noname KHÔNG tự được đọc: kiểm bố cục rồi thêm tên vào đây (theo thứ tự hiển thị).
TAB_NONAME = ["VN", "MY", "AMAZON CASE", "RETURN SENDER", "HOLD"]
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


class _HH:
    """Một dòng trong tab chuyến Hana: [ngày đóng, tracking, loại hàng, kg, tracking phụ, ghi chú]."""
    __slots__ = ("id", "tracking", "doi", "khoa", "khoa_doi", "ngay_dt", "tab", "ngay_dong", "thung")

    def __init__(self, i, tab, o, thung):
        g = lambda j: o[j] if j < len(o) else ""
        self.id, self.tab, self.thung = i, tab.strip(), thung
        self.tracking, self.doi = xj.hien_thi(g(1)), xj.hien_thi(g(4)) if xj.la_ma(g(4)) else ""
        self.khoa, self.khoa_doi = xj.cac_khoa(g(1)), xj.cac_khoa(self.doi)
        self.ngay_dong, self.ngay_dt = xj.hien_thi(g(0)), None


def la_tab_chuyen_hana(rows):
    """Tab chuyến Hana: trong vài dòng đầu có hàng tiêu đề "Ngày đóng chuyến | Trackings | Loại Hàng | Số Kg …".
    Ô "Ngày đóng chuyến" có khi bị gõ đè (tab H4 ghi "6") -> chấp nhận nếu có "Loại hàng | Số Kg"."""
    for o in rows[:5]:
        c = [" ".join((o[j] if j < len(o) else "").lower().split()) for j in range(4)]
        if c[1].startswith("tracking") and (c[0].startswith("ngày đóng chuyến")
                                            or (c[2].startswith("loại hàng") and c[3].startswith("số kg"))):
            return True
    return False


def _chuyen_hana(tabs):
    """tabs: {"<file> | <tab>": rows} của file Hana -> (các dòng hàng trong tab chuyến, tên các tab chuyến)."""
    ra, ten_tab = [], set()
    for ten, rows in tabs.items():
        tab = ten.split(" | ", 1)[1]
        if not la_tab_chuyen_hana(rows):
            continue
        ten_tab.add(tab.strip())
        thung = ""
        for o in rows:
            trk = o[1] if len(o) > 1 else ""
            m = _re_thung.fullmatch(xj.hien_thi(trk))
            if m:
                thung = m.group(1)
            elif xj.la_ma(trk) and not xj.la_ghi_chu_cat(trk):
                ra.append(_HH(len(ra), tab, o, thung))
    return ra, ten_tab


def _ten_chuyen_hana(tab):
    """"H8 30/11/26 - 518.2" -> "Hana H8 (30/11/26)"; tên khác giữ nguyên: "Hana Drop 29/10 180.15 V60"."""
    tab = tab.strip()
    m = _re_tab_h.fullmatch(tab.split(" - ")[0].strip())
    if m:
        return f"Hana {m.group(1).upper()}" + (f" ({m.group(2)})" if m.group(2) else "")
    return f"Hana {tab}"


_bo = {"phien_ban": None}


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
        cur.execute("""SELECT k.nguon_id, n.ten AS nguon, n.them_luc, k.stt, """ +
                    ", ".join("k." + c for c in COT) + """, k.ve_kho_ngay, k.dong_ngay
                       FROM ket_qua k JOIN nguon n ON n.id = k.nguon_id
                       WHERE n.kieu = 'JEN' ORDER BY k.nguon_id, k.stt""")
        cols = [c.name for c in cur.description]
        dong = [dict(zip(cols, r)) for r in cur.fetchall()]
        cur.execute("""SELECT n.ten, d.tab, d.dong, d.o FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
                       WHERE n.bat AND n.kieu = 'NONAME' AND upper(trim(d.tab)) = ANY(%s)
                       ORDER BY n.id, d.tab, d.dong""", (TAB_NONAME,))
        noname = _chi_muc_noname(cur.fetchall())
    hang = [_H(i, r) for i, r in enumerate(dong)]
    tabs_hana = xu_ly._hana(conn)
    hana = xj.doc_hana(tabs_hana, 0)
    ch, tab_ch = _chuyen_hana(tabs_hana)
    _bo.update(phien_ban=pb, dong=dong, khop=xj._tao_bo_khop(hang),
               hana=hana, khop_hana=xj._tao_bo_khop(hana), khop_ch=xj._tao_bo_khop(ch),
               tab_ch=tab_ch, noname=noname, tab_hana={t.split(" | ", 1)[1].strip() for t in tabs_hana},
               cap_nhat_luc=pb[0])
    log.info("Dựng chỉ mục tra: %d dòng ket_qua, %d mã Hana, %d dòng chuyến Hana (%d tab), %d khóa noname | %.1fs",
             len(dong), len(hana), len(ch), len(tab_ch), len(noname), time.time() - t0)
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


def _dong_ra(r):
    return {c: r[c] for c in COT} | {"nguon": r["nguon"], "ve_kho_ngay": r["ve_kho_ngay"]}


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
        kch = bo["khop_ch"](ma)
        kh = bo["khop_hana"](ma)
        if kch and (not khop or all(bo["dong"][h.id]["chuyen"] == xj.CHUA_XEP for h, _ in khop)):
            _len_chuyen_hana(x, [h for h, _ in kch], kh[0][0] if kh else None)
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
            x["dong"] = [_dong_ra(r) for r in rows]
        else:
            if kh:
                h = kh[0][0]
                giao = h.ghi_chu.replace("Hana chuyển sang", "").strip()
                x["trang_thai"] = (f"Đang ở kho Hana (scan {_ngay_ngan(h.ngay)})"
                                   + (f", đã chuyển sang Jen {giao}" if giao else "") + ", chưa đóng chuyến")
                x["loai"], x["nguon"] = "hana", "Kho Hana (SCAN)"
                x["_them"] = [f"Đang ở kho Hana (scan {_ngay_ngan(h.ngay)})"
                              + (f", đã chuyển sang Jen {giao}" if giao else "")]
                can_xoa.append(x)
                x["dong"] = [{c: "" for c in COT} | {
                    "tracking": h.tracking, "note": h.ghi_chu, "ngay_ve_kho": h.ngay, "tracking_doi": h.doi,
                    "kho": "Hana", "chuyen": xj.CHUA_XEP, "mau": "hana", "nguon": "Kho Hana (SCAN)"}]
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
    for x in nho.values():
        x["hien_thi"] = hien_thi(x, hom_nay)
        x.pop("_them", None)
    return {"cap_nhat_luc": bo["cap_nhat_luc"], "so_ma": len(kq), "ket_qua": kq}


def _len_chuyen_hana(x, ds, h_scan):
    """ds: các dòng _HH khớp mã (tab H*). h_scan: hàng trong tab SCAN Hana nếu có (lấy ngày về kho)."""
    x["trang_thai"] = "Đã lên chuyến " + ", ".join(_duy_nhat(_ten_chuyen_hana(h.tab) for h in ds))
    x["loai"], x["nguon"] = "da_dong", "Kho Hana (chuyến)"
    x["dong"] = [{c: "" for c in COT} | {
        "tracking": h.tracking, "note": "Chuyến Hana", "ngay_ve_kho": h_scan.ngay if h_scan else "",
        "tracking_doi": h.doi, "kho": "Hana", "chuyen": h.tab, "ngay_dong": h.ngay_dong, "track_dong": h.tracking, "thung": h.thung,
        "mau": "xanh", "nguon": "Kho Hana (chuyến)", "hana_chuyen": True} for h in ds]


def _la_dong_chuyen_hana(bo, tab, o):
    """Dòng đã xóa thuộc tab chuyến Hana? Tab còn trong file: theo hàng tiêu đề (bo["tab_ch"]).
    Tab đã đổi tên / xóa (không còn tiêu đề để xem): dòng có dạng [ngày đóng, tracking, …] và tab không phải SCAN."""
    tab = tab.strip()
    if tab in bo["tab_hana"]:
        return tab in bo["tab_ch"]
    return "SCAN" not in tab.upper() and len(o) > 1 and xj.la_ma(o[1]) and (not o[0].strip() or bool(xj.doc_ngay(o[0])))


def _ghi_chu_da_xoa(conn, ds, bo):
    """Mã không tìm thấy / đang ở Hana mà từng có trong dong_da_xoa:
    - dòng bị xóa khỏi tab chuyến Hana -> "Đã lên chuyến Hana H8 (30/11/26) (kho đã xóa dòng ngày …)";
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
        ds_xoa.sort(key=lambda r: not r[4])          # dòng chuyến Hana trước (sort giữ thứ tự xoa_luc mới trước)
        for nguon_ten, tab, ma, xoa_luc, mh in ds_xoa:
            ngay = f"{xoa_luc.astimezone(VN):%d/%m/%Y}"
            for m in ma:
                for x in khoa.get(m, ()):
                    if "đã xóa" in x["trang_thai"]:
                        continue
                    if mh:
                        x["trang_thai"] = (f"Đã lên chuyến {_ten_chuyen_hana(tab)}"
                                           f" (kho đã xóa dòng ngày {ngay})")
                        x["loai"] = "da_dong"
                        if not x["dong"]:
                            x["dong"] = [{c: "" for c in COT} | {"tracking": xj.hien_thi(x["ma"]), "kho": "Hana",
                                                                  "nguon": nguon_ten}]
                        for r in x["dong"]:
                            r.update(chuyen=tab, mau="xanh", hana_chuyen=True)
                        x.setdefault("_them", []).append(f"kho đã xóa dòng ngày {ngay} (tab {tab})")
                    elif x["loai"] == "khong_thay":
                        x["trang_thai"] += f" (kho đã xóa khỏi tab {tab} – {nguon_ten} ngày {ngay})"
                        x.setdefault("_them", []).append(f"kho đã xóa ngày {ngay} (tab {tab} – {nguon_ten})")


# ---------------- hiển thị cho tab "Tra" (Sheet Theo dõi chuyến) ----------------
TOM_TAT = {"da_dong": "Đã đóng chuyến", "chua_xep": "Chưa xếp chuyến", "khong_thay": "Không tìm thấy",
           "noname": "Ở noname"}
COT_HIEN = ["ngay_ve_kho", "kho", "chuyen", "ngay_dong", "track_dong", "repack1", "thung", "noname"]
_NOTE_DA_XU_LY = ("Tách", "Gộp", "wm", "Không scan", "Chuyến Hana", "Tracking đổi của")


def hien_thi(x, hom_nay):
    """Các cột của tab Tra: trang_thai chỉ 4 giá trị (Đã đóng / Chưa xếp / Ở noname / Không tìm thấy), note = mọi chi tiết (mỗi ý một dòng),
    các cột còn lại nối các dòng bằng xuống dòng (dòng trùng chỉ 1 lần)."""
    ma, rows = x["ma"], x["dong"]
    if not xj.chuan(ma):
        return {"trang_thai": "", "mau": "", "note": "", **{c: "" for c in COT_HIEN}}
    if x["loai"] in ("khong_thay", "noname"):
        tt = x["loai"]
    elif x["loai"] == "hana" or any(r["chuyen"] == xj.CHUA_XEP for r in rows):
        tt = "chua_xep"
    else:
        tt = "da_dong"
    k_ma = xj.cac_khoa(ma)
    note = []
    for r in rows:
        # mã cặp: tra mã chính -> mã đổi / tracking phụ; tra mã đổi -> mã chính
        cap = []
        if r["note"].startswith("Tracking đổi của "):
            cap.append(r["note"][len("Tracking đổi của "):])
        if r["tracking_doi"]:
            cap.append(r["tracking_doi"])
        if r["tracking"] and not (xj.cac_khoa(r["tracking"]) & k_ma):
            cap.append(r["tracking"])            # tra bằng đuôi / wm / thiếu 420 -> hiện mã đầy đủ
        note += [c for c in cap if not (xj.cac_khoa(c) & k_ma)]
    tach = [r for r in rows if r["cach_khop"] == "tach"]
    if tach:
        con = sum(1 for r in tach if r["chuyen"] == xj.CHUA_XEP)
        note.append(f"tách {len(tach)} kiện" + (f" – còn {con} kiện chưa xếp" if con else ""))
    elif len(rows) > 1:                          # vd cùng mã scan ở 2 kho: một kiện đã đi, một kiện còn
        con = sum(1 for r in rows if r["chuyen"] == xj.CHUA_XEP)
        if 0 < con < len(rows):
            note.append(f"{len(rows)} kiện – còn {con} kiện chưa xếp")
    for r in rows:
        if r["cach_khop"] == "gop":
            note.append(f"gộp kiện {r['track_dong']}" if r["track_dong"] else "gộp")
        elif r["cach_khop"] == "wm":
            note.append("wm")
        if r["note"] == xj.KHONG_SCAN:
            note.append("Không scan")
        elif r["note"] and r["note"] != "Hana chuyển sang" and not r["note"].startswith(_NOTE_DA_XU_LY):
            note.append(r["note"])               # vd "Hana chuyển sang 03/12"
        if r["chuyen"] == xj.CHUA_XEP and r.get("ve_kho_ngay"):
            note.append(f"tồn {(hom_nay - r['ve_kho_ngay']).days} ngày")
    note += x.get("_them", [])
    note += [f"cũng có ở {n}" for n in x["cung_co_o"]]

    bang = []
    for r in rows:
        h = {c: r.get(c, "") or "" for c in COT_HIEN}
        if r.get("hana_chuyen"):
            h["chuyen"] = _ten_chuyen_hana(r["chuyen"])
        if h not in bang:
            bang.append(h)
    ra = {"trang_thai": TOM_TAT[tt], "mau": tt, "note": "\n".join(_duy_nhat(note))}
    for c in COT_HIEN:
        gt = [h[c] for h in bang]
        # cả cột giống nhau (vd tách 3 kiện cùng ngày về kho, cùng chuyến) -> hiện 1 lần; khác nhau -> mỗi dòng một giá trị
        ra[c] = "" if not any(gt) else gt[0] if len(set(gt)) == 1 else "\n".join(gt)
    return ra
