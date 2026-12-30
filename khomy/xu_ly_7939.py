"""Bước 2 – xử lý file kho 7939 (kiểu nguồn HANA, file "Kho Hana 7939") thành bảng ket_qua, cùng cột với file Jen.

Quy ước (chốt với người dùng 05/12/2026):
- Bỏ 3 tab REPACK, NONAME, DANH SÁCH FILE.
- Tab kho = tab có chữ SCAN. Khối 4 cột [ngày giờ scan, tracking, tracking phụ, ghi chú], đầu khối nhận theo
  tiêu đề "Ngày giờ…". Tracking phụ = tracking đổi. Mỗi lượt scan ở SCAN DAILY là một dòng, Kho "7939 · <tab>".
  Scan Giao Tri = lô giao sang kho Jen: mã đã có ở SCAN DAILY thì không thành dòng riêng, chỉ ghi Note "Giao Tri 30/11";
  mã chỉ có ở Giao Tri thì thành dòng Kho "7939 · Scan Giao Tri".
- Tab chuyến = tab có hàng tiêu đề "Ngày đóng chuyến | Trackings | Loại hàng | Số Kg | Trackings phụ" (không theo tên).
  Dòng "Thùng N" mở thùng. Ô tracking có khoảng trắng + chữ ("Phong Ta #451616", "Thùng nhỏ") là ghi chú, bỏ qua.
- Mã Shopee "spGllRkGRkF" (không có chữ số) được coi là mã – chỉ ở file này.
- Thiếu ngày: lấy dòng trên (tô tím); ô chỉ có giờ thì ghép ngày dòng trên; ngày gõ nhầm (27/10/206) để nguyên.
- Khớp theo luật bước 2 (_tao_bo_khop): đúng mã, 420+ZIP, wm, đuôi số, tracking phụ.
  Tracking phụ ở tab chuyến (cột E) = tracking đổi của hàng khớp (khi hàng chưa có tracking đổi khác).
- Chuyến: tab chuyến 7939; không có thì chuyến Jen (mã có ở ket_qua file Jen đã lên chuyến); không có nữa thì
  * đã quét Giao Tri mà Jen chưa có mã: Chuyến "Đã giao Jen 30/11", Kho "7939 → Jen", Ngày đóng = lúc giao
    (Tổng quan tính tồn từ ngày này);
  * Jen đã có mã nhưng chưa xếp: Chuyến "Đã giao Jen", Note "Jen đã scan, chưa xếp" (bảng chưa đóng lấy dòng Jen);
  * còn lại "Chưa xếp chuyến".
- Dòng tab chuyến 7939 không thấy lượt scan nào -> "Không scan".

Sửa 30/12/2026 (docs/yeu-cau-7939-tri-va-khop-vn.md): Trí = Jen, hiển thị "Trí" (Kho "7939 → Trí").
- Trạng thái hàng 7939 chưa đóng chuyến (Note): "Còn ở 7939" / "Đã giao Trí 28/12 chiều – Trí chưa scan" /
  "Trí đã scan" (+ "7939 không ghi giao" nếu Scan Giao Tri không có). Mã chỉ có ở Scan Giao Tri: "7939 không scan nhận".
- Ngày giao = mốc ở cột F của Scan Giao Tri ("139 track drop ngay 28/12/26 AM", nằm ở mã cuối chuyến chở), áp dụng
  ngược lên tới sau mốc trước; mốc đầu chỉ áp dụng N dòng cuối (N = số ghi), dòng cũ hơn "không rõ ngày giao";
  dòng sau mốc cuối "chưa ghi ngày chở". Giờ ở Scan Giao Tri là giờ NHẬN chép từ SCAN DAILY, không dùng.
- Kiểm thùng: cột D (dòng cuối thùng) = số tracking của thùng; đếm khác -> thống kê kiem_thung (dòng, giờ, số ghi,
  số đếm, mã SCAN DAILY sát giờ đó không có trong Scan Giao Tri).
- Tab chuyến: ô Trackings là ghi chú (tên khách) mà Trackings phụ có mã -> lấy mã ở Trackings phụ.
"""
import datetime as dt
import re

from .xu_ly_jen import (CHUA_XEP, KHONG_GHI_GIAO, KHONG_SCAN, TRI_DA_SCAN, _Hang, _tao_bo_khop, cac_khoa, chuan,
                        doc_ngay, gan_noname, hien_thi, la_ghi_chu_cat, la_ma)

KHO = "7939"
TAB_BO = {"REPACK", "NONAME", "DANH SÁCH FILE"}
GIAO_JEN = "Đã giao Trí"
KHO_GIAO_JEN = "7939 → Trí"
NOTE_CHUYEN_JEN = "chuyến Trí"
CON_O_7939 = "Còn ở 7939"
TRI_CHUA_SCAN = "Trí chưa scan"
KHONG_SCAN_NHAN = "7939 không scan nhận"
KHONG_RO_GIAO = "không rõ ngày giao"
CHUA_GHI_CHO = "chưa ghi ngày chở"

_re_thung = re.compile(r"TH[UÙ]NG\s*(\d+)", re.I)
_re_spg = re.compile(r"sp[A-Za-z0-9]{9,}")
_re_chu = re.compile(r"[^\W\d_]{3,}")              # một từ ≥ 3 chữ cái (cả tiếng Việt)
_re_gio = re.compile(r"\d{1,2}:\d{2}(:\d{2})?")
_re_dang_ngay = re.compile(r"\d{1,2}/\d{1,2}/\d+")
_re_drop = re.compile(r"(\d+)\s*track\w*\s*drop\s*ng\w*\s*(\d{1,2})/(\d{1,2})/(\d{2,4})\s*(AM|PM)?", re.I)


def la_ma_7939(raw):
    t = hien_thi(raw)
    lot = re.sub(r"\([^)]*\)", "", t).strip()        # "1ZA567Y40301470053 (thung 9)": bỏ ghi chú trong ngoặc
    if re.search(r"\s", lot) and _re_chu.search(lot):  # "Phong Ta #451616", "1 thùng Phong Tạ Hà Nội"
        return False
    return la_ma(t) or bool(_re_spg.fullmatch(t))


def la_tab_chuyen(rows):
    """Trong vài dòng đầu có hàng tiêu đề "Ngày đóng chuyến | Trackings | Loại Hàng | Số Kg …".
    Ô "Ngày đóng chuyến" có khi bị gõ đè (tab H4 ghi "6") -> chấp nhận nếu có "Loại hàng | Số Kg"."""
    for o in rows[:5]:
        c = [" ".join((o[j] if j < len(o) else "").lower().split()) for j in range(4)]
        if c[1].startswith("tracking") and (c[0].startswith("ngày đóng chuyến")
                                            or (c[2].startswith("loại hàng") and c[3].startswith("số kg"))):
            return True
    return False


def ten_chuyen(tab):
    """"H8 30/11/26 - 518.2" -> "7939 H8 (30/11/26)"; tên khác: "7939 Drop 29/10 180.15 V60"."""
    tab = tab.strip()
    m = re.fullmatch(r"\s*(H\d+)\b\s*(\d{1,2}/\d{1,2}/\d{2,4})?", tab.split(" - ")[0].strip(), re.I)
    if m:
        return f"{KHO} {m.group(1).upper()}" + (f" ({m.group(2)})" if m.group(2) else "")
    return f"{KHO} {tab}"


def phan_loai_tab(tabs):
    scan, chuyen, bo, la = [], [], [], []
    for ten, rows in tabs.items():
        u = ten.strip().upper()
        if u in TAB_BO:
            bo.append(ten)
        elif "SCAN" in u:
            scan.append(ten)
        elif la_tab_chuyen(rows):
            chuyen.append(ten)
        else:
            la.append(ten)
    return scan, chuyen, bo, la


def _ngay_o(s, truoc):
    """Ô ngày của một dòng -> (chữ ngày dùng, lấy_từ_dòng_trên).
    Có ngày (kể cả gõ nhầm năm) -> giữ; chỉ có giờ -> ghép ngày dòng trên; trống / rác -> lấy dòng trên."""
    s = hien_thi(s)
    if doc_ngay(s) or _re_dang_ngay.match(s):
        return s, False
    if _re_gio.fullmatch(s) and doc_ngay(truoc):
        return truoc.split(" ")[0] + " " + s, True
    return truoc, bool(truoc)



# ---------------- đọc tab ----------------
def doc_scan(tabs, tab_scan):
    """Các lượt scan: [(tab, ngày, tracking, phụ, lấy_ngày_dòng_trên)] theo thứ tự tab, dòng."""
    luot = []
    for ten in tab_scan:
        rows = tabs[ten]
        if not rows:
            continue
        khoi = [i for i, c in enumerate(rows[0]) if c.strip().lower().startswith("ngày giờ")] or [0]
        truoc = {b: "" for b in khoi}
        for o in rows[1:]:
            g = lambda j: o[j] if j < len(o) else ""
            for b in khoi:
                ngay, trk, phu = g(b), g(b + 1), g(b + 2)
                if not la_ma_7939(trk) and la_ma_7939(phu):    # cột tracking trống, mã nằm ở cột phụ
                    trk, phu = phu, ""
                if not la_ma_7939(trk):
                    if doc_ngay(ngay):
                        truoc[b] = hien_thi(ngay)
                    continue
                if not la_ma_7939(phu) or cac_khoa(phu) & cac_khoa(trk):
                    phu = ""
                tren = truoc[b] or next((hien_thi(g(k)) for k in khoi if doc_ngay(g(k))), "")
                ngay, lay_tren = _ngay_o(ngay, tren)
                if doc_ngay(ngay):
                    truoc[b] = ngay
                luot.append((ten, ngay, trk, phu, lay_tren))
    return luot


def doc_chuyen(tabs, tab_chuyen):
    """Dòng hàng trong tab chuyến: dict(chuyen, ngay_dong, gio_tren, track_dong, phu, thung)."""
    ra = []
    for ten in tab_chuyen:
        thung, truoc, qua_tieu_de = "", "", False
        for o in tabs[ten]:
            g = lambda j: o[j] if j < len(o) else ""
            ma = hien_thi(g(1))
            if not qua_tieu_de and ma.lower().startswith("tracking"):
                qua_tieu_de = True
                continue
            m = _re_thung.fullmatch(ma)
            if m:
                thung = m.group(1)
                if doc_ngay(g(0)):
                    truoc = hien_thi(g(0))
                continue
            phu = hien_thi(g(4)) if la_ma_7939(g(4)) else ""
            if not la_ma_7939(ma) and re.fullmatch(r"[A-Za-z0-9]{8,}", phu):   # "<ghi chú> | <loại hàng> | | <mã>"
                ma, phu = phu, ""
            if not la_ma_7939(ma) or la_ghi_chu_cat(ma):
                continue
            ngay, gio_tren = _ngay_o(g(0), truoc)
            if doc_ngay(ngay):
                truoc = ngay
            ra.append({"chuyen": ten, "ngay_dong": ngay, "gio_tren": gio_tren, "track_dong": ma, "phu": phu,
                       "thung": thung})
    return ra


def _nhan_drop(m):
    """Mốc "139 track drop ngay 28/12/26 AM" -> ("28/12 sáng", date)."""
    d, mo, y = int(m[2]), int(m[3]), int(m[4])
    y += 2000 if y < 100 else 0
    buoi = {"AM": " sáng", "PM": " chiều"}.get((m[5] or "").upper(), "")
    try:
        ngay = dt.date(y, mo, d)
    except ValueError:
        ngay = None
    return f"{d:02d}/{mo:02d}{buoi}", ngay


def doc_giao_tri(rows, so_dong=None):
    """Tab Scan Giao Tri (dòng 0 = tiêu đề): A giờ nhận | B tracking | C phụ | D số tracking của thùng (dòng cuối thùng)
    | E người / ghi chú | F mốc chở "N track drop ngay dd/mm/yy AM|PM" (ở mã cuối chuyến chở).
    so_dong: số dòng thật trên sheet theo chỉ số của rows (None -> chỉ số + 1).
    Trả (ngay_giao {khóa: (nhãn, date|None)}, moc [{dong, nhan, ghi, dem}], thung [{dong, gio, ghi, dem, gio_ma}])."""
    g = lambda o, j: hien_thi(o[j]) if j < len(o) else ""
    nhan, moc, thung = {}, [], []
    doan, trong_thung, dau_tien = [], [], True

    def gan(ds, v):
        for o in ds:
            for k in cac_khoa(g(o, 1)) | cac_khoa(g(o, 2)):
                nhan.setdefault(k, v)

    for i, o in enumerate(rows[1:], 1):
        sd = so_dong[i] if so_dong and i < len(so_dong) else i + 1
        if g(o, 1) or la_ma_7939(g(o, 2)):          # mọi dòng có ô tracking (cả "Sp # sxkp" không có số)
            doan.append(o)
            trong_thung.append(o)
        m = _re_drop.search(" ".join(g(o, j) for j in range(4, len(o))))
        if m:
            nh, ngay = _nhan_drop(m)
            n = int(m[1])
            ap = doan[-n:] if dau_tien else doan
            gan(ap, (nh, ngay))
            gan(doan[:len(doan) - len(ap)], (KHONG_RO_GIAO, None))
            moc.append({"dong": sd, "nhan": nh, "ghi": n, "dem": len(doan)})
            doan, dau_tien = [], False
        so = g(o, 3)
        if so.isdigit():
            thung.append({"dong": sd, "gio": g(o, 0), "ghi": int(so), "dem": len(trong_thung),
                          "gio_ma": [doc_ngay(g(x, 0)) for x in trong_thung]})
            trong_thung = []
    gan(doan, (CHUA_GHI_CHO, None))
    return nhan, moc, thung


def _kiem_thung(thung, luot, khoa_giao):
    """Thùng đếm khác số ghi ở cột D -> {dong, gio, ghi, dem, nghi_sot}: nghi_sot = mã SCAN DAILY có giờ nhận trong
    khoảng giờ của thùng (±2 phút) mà không có trong Scan Giao Tri."""
    ra = []
    for t in thung:
        if t["dem"] == t["ghi"]:
            continue
        gio = [d for d in t["gio_ma"] if d]
        sot = []
        if gio:
            tu, den = min(gio) - dt.timedelta(minutes=2), max(gio) + dt.timedelta(minutes=2)
            for ten, ngay, trk, phu, _ in luot:
                d = doc_ngay(ngay)
                if ("GIAO" not in ten.upper() and d and tu <= d <= den
                        and not (cac_khoa(trk) | cac_khoa(phu)) & khoa_giao and hien_thi(trk) not in sot):
                    sot.append(hien_thi(trk))
        ra.append({"dong": t["dong"], "gio": t["gio"], "ghi": t["ghi"], "dem": t["dem"], "nghi_sot": sot[:10]})
    return ra


def _chu_giao(nh):
    """"28/12 chiều" -> "28/12 chiều"; "không rõ ngày giao" -> "(không rõ ngày giao)"."""
    return nh if nh[:1].isdigit() else f"({nh})"


# ---------------- xử lý chính ----------------
def xu_ly(tabs, noname_rows=(), jen_rows=(), so_dong=None):
    """tabs: {tên tab: [mảng ô]} file 7939. jen_rows: các dòng ket_qua của file Jen (dict có tracking, tracking_doi,
    track_dong, chuyen, ngay_dong, thung, repack1). Trả (dòng kết quả, thống kê)."""
    tab_scan, tab_chuyen, tab_bo, tab_la = phan_loai_tab(tabs)
    luot = doc_scan(tabs, tab_scan)

    # Giao Tri: ngày giao sớm nhất theo khóa mã
    giao = {}
    for ten, ngay, trk, phu, _ in luot:
        if "GIAO" in ten.upper() and doc_ngay(ngay):
            for k in cac_khoa(trk) | cac_khoa(phu):
                if k not in giao or doc_ngay(ngay) < doc_ngay(giao[k]):
                    giao[k] = ngay
    khoa_daily = set()
    for ten, ngay, trk, phu, _ in luot:
        if "GIAO" not in ten.upper():
            khoa_daily |= cac_khoa(trk) | cac_khoa(phu)
    giao_dau = min((doc_ngay(ngay) for ten, ngay, *_ in luot if "GIAO" in ten.upper() and doc_ngay(ngay)), default=None)
    ngay_giao, moc_giao, kiem_thung = {}, [], []
    for ten in tab_scan:
        if "GIAO" in ten.upper():
            ng, mc, th = doc_giao_tri(tabs[ten], (so_dong or {}).get(ten))
            for k, v in ng.items():
                ngay_giao.setdefault(k, v)
            moc_giao += mc
            kiem_thung += _kiem_thung(th, luot, set(giao))

    hang, ngay_tren = [], set()
    for ten, ngay, trk, phu, lay_tren in luot:
        if "GIAO" in ten.upper() and (cac_khoa(trk) | cac_khoa(phu)) & khoa_daily:
            continue
        h = _Hang(len(hang), f"{KHO} · {ten.strip()}", 0, ngay, trk, phu)
        h.ghi_chu = next((giao[k] for k in h.khoa | h.khoa_doi if k in giao), "")   # lúc giao Jen
        if lay_tren:
            ngay_tren.add(h.id)
        hang.append(h)

    # Tab chuyến 7939
    khop = _tao_bo_khop(hang)
    khong_scan, phu_bo = [], []
    for e in doc_chuyen(tabs, tab_chuyen):
        moc = doc_ngay(e["ngay_dong"])
        kq = khop(e["track_dong"], moc)
        if not kq and e["phu"]:
            kq = khop(e["phu"], moc)
        if not kq:
            khong_scan.append(e)
            continue
        for h, cach in kq:
            h.chuyen.append((e, cach, None))
            # tracking phụ ở tab chuyến = tracking đổi của hàng (nếu hàng chưa có tracking đổi khác)
            kp = cac_khoa(e["phu"])
            if kp and not kp & (h.khoa | h.khoa_doi):
                if not h.doi:
                    h.doi, h.khoa_doi = e["phu"], kp
                else:
                    phu_bo.append((e["chuyen"], e["track_dong"], e["phu"]))

    # Chuyến Jen / mã Jen đã có
    jen_ch, jen_co = {}, set()
    jen_hang = []                               # dòng Jen dạng hàng cho _tao_bo_khop (khớp như Tra: 10 số cuối, wm…)
    for r in jen_rows:
        if r["note"] == KHONG_SCAN or str(r["note"]).startswith("Tracking đổi của "):
            continue
        jh = _Hang(len(jen_hang), "", 0, "", r["tracking"] or r["track_dong"], r["tracking_doi"])
        jh.khoa |= cac_khoa(r["track_dong"]) if la_ma(r["track_dong"]) else set()
        jh.ghi_chu = r
        jen_hang.append(jh)
    khop_jen = _tao_bo_khop(jen_hang)
    for r in jen_rows:
        ks = set()
        for x in (r["tracking"], r["tracking_doi"], r["track_dong"]):
            ks |= cac_khoa(x)
        jen_co |= ks
        if r["chuyen"] != CHUA_XEP:
            e = {"chuyen": r["chuyen"], "ngay_dong": r["ngay_dong"], "gio_tren": False, "track_dong": r["track_dong"],
                 "thung": r["thung"], "repack1": r["repack1"], "jen": True}
            for k in ks:
                ds = jen_ch.setdefault(k, [])
                if e not in ds:
                    ds.append(e)

    gan_noname(hang, noname_rows)

    # Dựng bảng
    xa = dt.datetime(9999, 1, 1)
    hang.sort(key=lambda h: (h.ngay_dt or xa, h.id))
    ra, tk = [], {"len_7939": 0, "len_jen": 0, "giao_jen": 0, "jen_chua_xep": 0}
    for h in hang:
        khoa = h.khoa | h.khoa_doi
        ds = sorted(h.chuyen, key=lambda x: doc_ngay(x[0]["ngay_dong"]) or xa)
        loai = "len_7939" if ds else ""
        co_jen = bool(khoa & jen_co)
        if not ds:
            ej = next((jen_ch[k] for k in khoa if k in jen_ch), None)
            if not ej and not co_jen:           # không trùng đúng mã: khớp như Tra (đuôi 10 số, wm…)
                kj = [jh.ghi_chu for jh, _ in khop_jen(h.tracking)] or (
                    [jh.ghi_chu for jh, _ in khop_jen(h.doi)] if h.doi else [])
                co_jen = bool(kj)
                ej = [{"chuyen": r["chuyen"], "ngay_dong": r["ngay_dong"], "gio_tren": False,
                       "track_dong": r["track_dong"], "thung": r["thung"], "repack1": r["repack1"], "jen": True}
                      for r in kj if r["chuyen"] != CHUA_XEP] or None
            if ej:
                ds, loai = [(e, "khop", None) for e in ej], "len_jen"
        if not ds:
            ds = [(None, "", None)]
            if h.ghi_chu or co_jen:
                loai = "jen_chua_xep" if co_jen else "giao_jen"
        if loai:
            tk[loai] += 1
        nh_giao, ngay_giao_h = next((ngay_giao[k] for k in khoa if k in ngay_giao), (KHONG_RO_GIAO, None))
        cg = _chu_giao(nh_giao)
        for e, cach, _ in ds:
            note, mau, kho, chuyen, ngay_dong = [], [], h.kho, CHUA_XEP, ""
            if cach in ("wm",):
                note.append("wm")
            if h.ghi_chu and loai != "giao_jen" and e is not None:
                note.append(f"giao Trí {cg}")
            if e is None:
                if loai == "giao_jen":
                    chuyen, kho = f"{GIAO_JEN} {cg}", KHO_GIAO_JEN
                    ngay_dong = f"{ngay_giao_h:%d/%m/%Y}" if ngay_giao_h else h.ghi_chu   # tồn tính từ ngày giao
                    note.append(f"{chuyen} – {TRI_CHUA_SCAN}")
                    mau.append("giao_jen")
                elif loai == "jen_chua_xep":
                    chuyen = GIAO_JEN + (f" {cg}" if h.ghi_chu else "")
                    note.append(TRI_DA_SCAN)
                    if not h.ghi_chu and giao_dau and h.ngay_dt and h.ngay_dt >= giao_dau:
                        note.append(KHONG_GHI_GIAO)
                    mau.append("giao_jen")
                else:
                    note.append(CON_O_7939)
                    mau.append("chua_xep")
            else:
                chuyen, ngay_dong = e["chuyen"], e["ngay_dong"]
                if e.get("jen"):
                    note.append(NOTE_CHUYEN_JEN)
                if cach != "khop" or h.doi:
                    mau.append("xanh")
                if e["gio_tren"]:
                    mau.append("gio_tren")
            if "GIAO" in h.kho.upper():
                note.append(KHONG_SCAN_NHAN)            # có ở Scan Giao Tri mà không có SCAN DAILY
            if h.id in ngay_tren:
                mau.append("ngay_tren")
            dong = {
                "tracking": h.tracking, "note": "; ".join(note), "ngay_ve_kho": h.ngay, "tracking_doi": h.doi,
                "kho": kho, "chuyen": chuyen, "ngay_dong": ngay_dong,
                "track_dong": e["track_dong"] if e else "", "repack1": (e or {}).get("repack1", ""), "repack2": "",
                "thung": e["thung"] if e else "", "noname": h.noname, "mau": " ".join(mau), "cach_khop": cach,
            }
            ra.append(dong)
            if h.doi:
                ra.append({**dong, "tracking": h.doi, "tracking_doi": "",
                           "note": f"Tracking đổi của {h.tracking}"})
    for e in sorted(khong_scan, key=lambda e: doc_ngay(e["ngay_dong"]) or xa):
        ra.append({"tracking": "", "note": KHONG_SCAN, "ngay_ve_kho": "", "tracking_doi": e["phu"], "kho": "",
                   "chuyen": e["chuyen"], "ngay_dong": e["ngay_dong"], "track_dong": e["track_dong"],
                   "repack1": "", "repack2": "", "thung": e["thung"], "noname": "",
                   "mau": "khong_scan" + (" gio_tren" if e["gio_tren"] else ""), "cach_khop": ""})

    tk.update({
        "tab_kho": tab_scan, "tab_repack": [], "tab_chuyen": tab_chuyen, "tab_bo": tab_bo, "tab_la": tab_la,
        "luot_scan": len(luot), "hang_kho": len(hang), "dong_ra": len(ra),
        "chua_xep": sum(1 for r in ra if r["chuyen"] == CHUA_XEP),
        "khong_scan": len(khong_scan), "ngay_tren": len(ngay_tren),
        "moc_giao": moc_giao, "kiem_thung": kiem_thung, "phu_chuyen_bo": phu_bo[:20], "hana": 0, "nhom_gop": 0, "manh_tach": 0,
    })
    return ra, tk
