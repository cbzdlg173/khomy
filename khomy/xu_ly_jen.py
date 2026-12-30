"""Bước 2 – xử lý file kho kiểu Jen (vd "VMC 9/2026") thành bảng theo dõi.

Đầu vào: các tab thô của file (tab kho, REPACK*, tab chuyến) + các dòng tab VN của file noname.
Đầu ra: danh sách dòng kết quả, mỗi dòng là một dict (xem COT).

Quy ước (đã chốt với người dùng 04/12/2026):
- Tab kho: mỗi khối scan 3 cột cạnh nhau = [ngày về kho, tracking, tracking đổi].
- Tab REPACK*: [giờ repack, mã, loại hàng].
    * Gộp: dòng mã 4–5 số (vd 9001, 10038, 12002) LUÔN mở kiện gộp mới, có hay không loại hàng; mã 3–6 số
      khác chỉ mở khi có loại hàng. Con = các dòng ngay sau để trống loại hàng, dừng ở dòng có loại hàng
      hoặc mã 4–5 số khác (sửa 05/12/2026; mã 6 số là đuôi tracking, vd 385245).
    * Tách: dòng "<đuôi tracking>-n" (vd 79477-1) ngay sau dòng repack của tracking gốc.
      Số kiện = số dòng "-n" trong REPACK; kiện chưa có trong tab chuyến nào -> dòng "Chưa xếp chuyến" của
      tracking gốc (Note "Tách", track đóng chuyến = mã kiện, repack 1 = giờ repack kiện đó).
      Tracking gốc tìm ở kho Jen -> tab SCAN file 7939 -> noname (đuôi số chỉ nhận khi duy nhất); không thấy thì
      kiện đã lên chuyến là "Không scan", kiện chưa lên chuyến là dòng riêng không tracking,
      Note "Tách, không có tracking gốc trong kho".
- Tab chuyến: tab có dòng "V1", "V2"… (mở thùng); các dòng sau thuộc thùng đó.
  Dòng trống giờ thì lấy giờ dòng trên và đánh dấu để tô màu khác.
- Một tracking scan ở 2 tab kho thì giữ nguyên 2 dòng.
- Tracking đổi: thêm một dòng ngay dưới, Note "Tracking đổi của …".
"""
import datetime as dt
import re

COT = ["tracking", "note", "ngay_ve_kho", "tracking_doi", "kho", "chuyen", "ngay_dong",
       "track_dong", "repack1", "repack2", "thung", "noname", "mau", "cach_khop"]

CHUA_XEP = "Chưa xếp chuyến"
KHONG_SCAN = "Không scan"
TACH_KHONG_GOC = "Tách, không có tracking gốc trong kho"
NHAN_GOC = "Tách, đi bằng nhãn tracking gốc"     # kiện thiếu lấp bằng dòng mã gốc trên tab chuyến
KHO_7939_JEN = "7939 · Giao Tri"      # hàng file 7939 (kho Hana) lên chuyến Jen mà kho Jen không scan
NOTE_7939_JEN = "7939 chuyển sang"

_re_v = re.compile(r"V\d+", re.I)
_re_wm = re.compile(r"([A-Z]\d{5})(?:[^A-Z0-9]*E\d{2,4})?")
_re_wm_dao = re.compile(r"E\d{2,4}([A-Z]\d{5})")
_re_6so = re.compile(r"\d{6,7}")          # mã Trí scan chỉ 6–7 số cuối (618445, 9886262)
TRI_DA_SCAN = "Trí đã scan"
KHONG_GHI_GIAO = "7939 không ghi giao"
_re_manh = re.compile(r"([A-Z0-9]{4,10})-(\d{1,2})")
_re_ma_gop = re.compile(r"\d{3,6}")         # mã 3–6 số có loại hàng: mở kiện gộp (luật cũ)
_re_kien_gop = re.compile(r"\d{4,5}")       # mã kiện gộp thật (9001, 10038, 12002…): luôn mở kiện gộp, kể cả quên loại hàng
_re_ghi_chu_cat = re.compile(r"KG|KIEN|CIGAR|PHONE|LAP|BAO\s*TH|BOX", re.I)
_re_ngay = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?")


# ---------------- tiện ích ----------------
def doc_ngay(s):
    m = _re_ngay.match((s or "").strip())
    if not m:
        return None
    d, mo, y, h, mi, se = m.groups()
    try:
        return dt.datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(se or 0))
    except ValueError:
        return None


def hien_thi(s):
    """Chữ để hiển thị: bỏ ký tự ẩn của máy scan, bỏ khoảng trắng thừa."""
    return (s or "").replace("\x1d", "").strip()


def _con_gop(rows, i):
    """Mã con của kiện gộp mở ở rows[i]: các dòng sau trống loại hàng, dừng ở dòng có loại hàng hoặc ở mã
    kiện gộp 4–5 số khác (kho có khi quên điền loại hàng ở dòng kiện gộp, vd 12002 sau 12001).
    Mã 6 số trong REPACK là đuôi tracking (vd 385245, 662209), không phải kiện gộp."""
    con = []
    for o in rows[i + 1:]:
        if (o[2].strip() if len(o) > 2 else "") or _re_kien_gop.fullmatch(chuan(o[1])):
            break
        con.append(o[1].strip())
    return con


def chuan(s):
    """Khóa so khớp: viết hoa, bỏ ký tự ẩn/khoảng trắng, bỏ ghi chú trong ngoặc có chữ."""
    s = (s or "").replace("\x1d", "")
    s = re.sub(r"\((?=[^)]*[^\d)])[^)]*\)", "", s)          # (ghi chú) có chữ -> bỏ
    s = re.sub(r"[\s()]", "", s).upper()
    return re.sub(r"[^0-9A-Z]+$", "", s)                     # ký tự lạ ở cuối ("s03698E3501`") -> bỏ (30/12/2026)


def wm_goc(raw):
    """Mã Walmart gốc "X12345" (không phân biệt hoa thường) của: X12345, X12345E678, X12345\\E678 (ký tự lạ giữa),
    dạng đảo E1090E43912 (-> E43912). Không phải mã wm -> "" (chốt 30/12/2026)."""
    k = chuan(raw)
    m = _re_wm.fullmatch(k) or _re_wm_dao.fullmatch(k)
    return m.group(1) if m else ""


def la_fedex34(k):
    """Mã vạch FedEx 34 số (tracking = 12 số cuối). k đã chuẩn hóa."""
    return len(k) == 34 and k.isdigit() and k[:2] in ("96", "10", "11", "12", "13")


def cac_khoa(raw):
    """Các khóa của một mã: dạng chuẩn + phần tracking USPS nếu có tiền tố 420+ZIP
    + tracking FedEx 12 số cuối nếu là mã vạch FedEx 34 số bắt đầu 96 / 10 / 11 / 12 / 13 (chốt 05/12/2026)."""
    k = chuan(raw)
    if not k:
        return set()
    ks = {k}
    if la_fedex34(k):
        ks.add(k[-12:])
    if k.startswith("420") and k.isdigit():
        if "\x1d" in (raw or ""):
            loi = chuan(raw.split("\x1d", 1)[1])
            if loi:
                ks.add(loi)
        for n in (8, 12):                                    # 420 + ZIP5 / ZIP9
            loi = k[n:]
            if len(loi) in (22, 26, 30) and loi[0] == "9":
                ks.add(loi)
    return ks


def la_ghi_chu_cat(raw):
    """Dòng ghi chú cắt chuyến trong tab chuyến, vd "37KIEN 579.7KG", "18.35KG CIGAR", "87LAP, 26PHONE"."""
    t = (raw or "").strip()
    return bool(_re_ghi_chu_cat.search(t)) and bool(re.search(r"[\s,]|\dKG", t, re.I))


def la_ma(raw):
    """Có phải một mã hàng không (loại 'WALMART', '29.8', ô trống…)."""
    k = chuan(raw)
    return len(k) >= 4 and any(c.isdigit() for c in k) and not re.fullmatch(r"\d{1,3}(\.\d+)?|\d+\.\d+", k)


# ---------------- phân loại tab ----------------
def la_tab_chuyen(rows):
    return any(len(o) > 1 and _re_v.fullmatch(o[1].strip()) for o in rows[:60])


def phan_loai_tab(tabs):
    kho, repack, chuyen = [], [], []
    for ten, rows in tabs.items():
        if ten.strip().upper().startswith("REPACK"):
            repack.append(ten)
        elif la_tab_chuyen(rows):
            chuyen.append(ten)
        else:
            kho.append(ten)
    return kho, repack, chuyen


# ---------------- xử lý chính ----------------
class _Hang:
    __slots__ = ("id", "kho", "dong", "ngay", "ngay_dt", "tracking", "doi", "khoa", "khoa_doi",
                 "repack", "chuyen", "noname", "ghi_chu", "ma_ngan")

    def __init__(self, i, kho, dong, ngay, tracking, doi):
        self.id, self.kho, self.dong = i, kho, dong
        self.ngay, self.ngay_dt = hien_thi(ngay), doc_ngay(ngay)
        self.tracking, self.doi = hien_thi(tracking), hien_thi(doi)
        self.khoa, self.khoa_doi = cac_khoa(tracking), cac_khoa(doi)
        self.repack = ""
        self.chuyen = []          # [(entry, cach, manh)]
        self.noname = ""
        self.ghi_chu = ""
        self.ma_ngan = ""         # Trí scan mã 6 số, đã nối với mã đủ trong file 7939


def noi_ma_ngan(hang, ds7939):
    """Mã 6–7 số Trí scan (vd 618445, 9886262) -> mã đủ trong file 7939 (SCAN DAILY / Scan Giao Tri) có đuôi đó
    (chốt 30/12/2026):
    ưu tiên mã cùng tracking phụ; không thì mã đủ phải duy nhất và 7939 scan không sau ngày Trí scan quá 1 ngày.
    Hàng được nối: tracking = mã đủ, giữ khóa mã ngắn, ma_ngan = mã ngắn. Trả số mã đã nối."""
    duoi = {}
    for g in ds7939:
        k = chuan(g.tracking)
        for n in (6, 7):
            if len(k) > n:
                duoi.setdefault(k[-n:], {}).setdefault(k, g)
    so = 0
    for h in hang:
        ung = duoi.get(chuan(h.tracking)) if _re_6so.fullmatch(chuan(h.tracking)) else None
        if not ung:
            continue
        cung_phu = [g for g in ung.values() if h.khoa_doi & (g.khoa | g.khoa_doi)]
        if len(cung_phu) == 1:
            g = cung_phu[0]
        elif len(ung) == 1:
            g = next(iter(ung.values()))
            if g.ngay_dt and h.ngay_dt and g.ngay_dt.date() > h.ngay_dt.date() + dt.timedelta(days=1):
                continue
        else:
            continue
        h.ma_ngan, h.tracking, h.khoa = h.tracking, g.tracking, h.khoa | g.khoa
        so += 1
    return so


def khoa_giao_tri(hana_tabs):
    """(khóa mã có ở tab Scan Giao Tri, ngày scan sớm nhất của tab đó) của file 7939."""
    ks, dau = set(), None
    for ten, rows in (hana_tabs or {}).items():
        if "SCAN" in ten.upper() and "GIAO" in ten.upper():
            for o in rows[1:]:
                for c in o[1:3]:
                    if la_ma(c):
                        ks |= cac_khoa(c)
                d = doc_ngay(o[0]) if o else None
                if d and (dau is None or d < dau):
                    dau = d
    return ks, dau


def _tao_bo_khop(hang):
    """Tạo hàm khớp mã cho danh sách hàng: đúng mã -> wm -> đuôi số. Trả hàm(raw, mốc) -> [(hàng, cách)]."""
    theo_khoa = {}                    # khóa -> [(hàng, là_mã_đổi)]
    duoi = {n: {} for n in range(5, 11)}
    wm6 = {}
    theo_id = {}
    for h in hang:
        theo_id[h.id] = h
        for ks, la_doi in ((h.khoa, False), (h.khoa_doi, True)):
            for k in ks:
                theo_khoa.setdefault(k, []).append((h, la_doi))
                for n in range(5, 11):
                    if len(k) >= n:
                        duoi[n].setdefault(k[-n:], set()).add(h.id)
                if wm_goc(k):
                    wm6.setdefault(wm_goc(k), set()).add(h.id)

    def khop(raw, moc=None):
        ks = cac_khoa(raw)
        if not ks:
            return []
        kq = {}
        for k in ks:
            for h, la_doi in theo_khoa.get(k, ()):
                kq.setdefault(h.id, (h, "doi" if la_doi else "khop"))
        if kq:
            return list(kq.values())
        k = chuan(raw)
        if wm_goc(k) in wm6:
            return [(theo_id[i], "wm") for i in sorted(wm6[wm_goc(k)])]
        # Mã ngắn (≤10 ký tự, vd "158015") chính là đuôi -> khớp theo đúng độ dài của nó.
        # Mã dài khác hẳn -> chỉ chấp nhận khi trùng đủ 10 ký tự cuối (tránh trùng đuôi 5–6 số ngẫu nhiên).
        for n in ([len(k)] if 5 <= len(k) <= 10 else [10] if len(k) > 10 else []):
            ids = duoi[n].get(k[-n:], set())
            if moc:
                ids = {i for i in ids if not theo_id[i].ngay_dt or theo_id[i].ngay_dt <= moc + dt.timedelta(days=1)}
            trks = {theo_id[i].tracking.upper() for i in ids}
            if len(trks) == 1:
                return [(theo_id[i], "duoi") for i in sorted(ids)]
            if len(trks) > 1:
                return []          # nhiều hàng trùng đuôi: không đoán
        return []
    return khop


def doc_hana(hana_tabs, id_bat_dau):
    """Hàng của kho 7939 (Hana) từ các tab có chữ SCAN (SCAN DAILY…, Scan Giao Tri).
    Mỗi khối 4 cột = [ngày giờ scan, tracking, tracking phụ, ghi chú]. Một tracking chỉ giữ một hàng:
    ngày về kho = lần scan sớm nhất ở tab SCAN DAILY, kèm ngày ở tab "Scan Giao Tri" (lô gửi sang Jen)."""
    gop = {}
    for ten, rows in (hana_tabs or {}).items():
        if "SCAN" not in ten.upper():
            continue
        giao = "GIAO" in ten.upper()
        dau = rows[0] if rows else []
        khoi = [i for i, c in enumerate(dau) if c.strip().lower().startswith("ngày giờ")] or [0]
        for o in rows:
            for b in khoi:
                ngay, trk = (o[b] if b < len(o) else ""), (o[b + 1] if b + 1 < len(o) else "")
                phu = o[b + 2] if b + 2 < len(o) else ""
                if not doc_ngay(ngay) or not la_ma(trk):
                    continue
                if not la_ma(phu) or cac_khoa(phu) & cac_khoa(trk):
                    phu = ""
                k = chuan(trk)
                g = gop.setdefault(k, {"trk": trk, "phu": "", "ve": None, "giao": None})
                g["phu"] = g["phu"] or phu
                d = doc_ngay(ngay)
                if giao:
                    if not g["giao"] or d < doc_ngay(g["giao"]):
                        g["giao"] = hien_thi(ngay)
                elif not g["ve"] or d < doc_ngay(g["ve"]):
                    g["ve"] = hien_thi(ngay)
    hang = []
    for g in gop.values():
        h = _Hang(id_bat_dau + len(hang), KHO_7939_JEN, 0, g["ve"] or g["giao"] or "", g["trk"], g["phu"])
        h.ghi_chu = NOTE_7939_JEN + (f" {g['giao'].split(' ')[0]}" if g["giao"] else "")
        hang.append(h)
    return hang


def gan_noname(hang, noname_rows):
    """Cột noname = ngày (không giờ) của mã ở tab VN file noname (cột B, C)."""
    nn = {}
    for o in noname_rows:
        ngay = o[0].strip().split(" ")[0] if o else ""
        for c in o[1:3]:
            for k in cac_khoa(c):
                nn.setdefault(k, ngay)
    for h in hang:
        for k in h.khoa | h.khoa_doi:
            if k in nn:
                h.noname = nn[k]
                break


def xu_ly(tabs, noname_rows=(), hana_tabs=None, noname_tat_ca=()):
    """tabs: {tên tab: [mảng ô]} của một file Jen. noname_rows: các dòng tab VN file noname (cột noname).
    noname_tat_ca: [(tab, ô)] mọi tab noname được tra – chỉ dùng tìm tracking gốc của kiện tách.
    Trả về (dòng kết quả, thống kê)."""
    tab_kho, tab_repack, tab_chuyen = phan_loai_tab(tabs)
    hana = []                 # hàng 7939 (Hana) gửi sang, tạo khi cần (một list duy nhất, không gán lại)
    goc_nn = []               # hàng noname làm tracking gốc của kiện tách
    bo_phu = {}               # bộ khớp phụ (7939, noname) tạo khi cần

    def khop_hana():
        if "hana" not in bo_phu:
            if hana_tabs:
                hana.extend(doc_hana(hana_tabs, 10 ** 7))
            bo_phu["hana"] = _tao_bo_khop(hana)
        return bo_phu["hana"]

    def tim_goc(goc, moc):
        """Tracking gốc của kiện tách: kho Jen -> file 7939 (tab SCAN) -> noname; đuôi số chỉ nhận khi duy nhất."""
        kq = khop_co_ban(goc, moc) or khop_hana()(goc, moc)
        if kq:
            return kq
        if "nn" not in bo_phu:
            for tab, o in noname_tat_ca:
                g = lambda j: o[j] if j < len(o) else ""
                if la_ma(g(1)) or la_ma(g(2)):
                    trk, phu = (g(1), g(2)) if la_ma(g(1)) else (g(2), "")
                    goc_nn.append(_Hang(2 * 10 ** 7 + len(goc_nn), f"Noname · {tab.strip()}", 0, g(0), trk,
                                        phu if la_ma(phu) else ""))
            bo_phu["nn"] = _tao_bo_khop(goc_nn)
        return bo_phu["nn"](goc, moc)

    # 1. Hàng trong kho
    hang = []
    for ten in tab_kho:
        for so_dong, o in enumerate(tabs[ten], 1):
            for b in range(0, len(o), 3):
                ngay, trk = o[b], (o[b + 1] if b + 1 < len(o) else "")
                doi = o[b + 2] if b + 2 < len(o) else ""
                if not la_ma(trk) and la_ma(doi):     # cột tracking trống, mã nằm ở cột thứ 3
                    trk, doi = doi, ""
                if not la_ma(trk):
                    continue
                if not la_ma(doi) or cac_khoa(doi) & cac_khoa(trk):
                    doi = ""
                hang.append(_Hang(len(hang), ten, so_dong, ngay, trk, doi))

    # Mã 6–7 số Trí scan -> mã đủ trong file 7939 (chốt 30/12/2026)
    ds7939 = doc_hana(hana_tabs, 3 * 10 ** 7) if hana_tabs else []
    so_noi = noi_ma_ngan(hang, ds7939)
    khoa_7939 = set()
    for g in ds7939:
        khoa_7939 |= g.khoa | g.khoa_doi
    giao_tri, giao_dau = khoa_giao_tri(hana_tabs)

    khop_co_ban = _tao_bo_khop(hang)

    # 2. Repack: giờ repack, nhóm gộp, mảnh tách
    gop = {}        # khóa mã kiện gộp -> [mã con]
    manh = {}       # khóa mảnh "79477-1" -> (mã gốc hoặc None, giờ repack, chữ mã kiện)
    gio_repack_ma = {}
    for ten in tab_repack:
        rows = [o for o in tabs[ten] if len(o) > 1 and o[1].strip()]
        for i, o in enumerate(rows):
            gio, ma = o[0].strip(), o[1].strip()
            loai = o[2].strip() if len(o) > 2 else ""
            k = chuan(ma)
            gio_repack_ma.setdefault(k, gio)
            # gộp
            if _re_kien_gop.fullmatch(k) or (loai and _re_ma_gop.fullmatch(k)):
                con = _con_gop(rows, i)
                if con:
                    gop[k] = con
                    continue
            # tách
            m = _re_manh.fullmatch(k)
            if m:
                goc = None
                for j in range(i - 1, max(-1, i - 40), -1):
                    kj = chuan(rows[j][1])
                    if not _re_manh.fullmatch(kj) and kj.endswith(m.group(1)):
                        goc = rows[j][1].strip()
                        break
                manh[k] = (goc, gio, ma)
                continue
            for h, _ in khop_co_ban(ma, doc_ngay(gio)):
                if not h.repack:
                    h.repack = gio

    # 3. Tab chuyến
    khong_scan = []
    manh_da_len = set()     # kiện tách đã có trong một tab chuyến
    for ten in tab_chuyen:
        thung, gio_truoc = "", ""
        for o in tabs[ten]:
            ma = o[1].strip() if len(o) > 1 else ""
            gio = o[0].strip() if o else ""
            if _re_v.fullmatch(ma):
                thung = ma.upper()
                if gio:
                    gio_truoc = gio
                continue
            if not la_ma(ma) or la_ghi_chu_cat(ma):
                continue
            gio_tren = False
            if not gio:
                gio, gio_tren = gio_truoc, True
            else:
                gio_truoc = gio
            e = {"chuyen": ten, "ngay_dong": gio, "gio_tren": gio_tren, "track_dong": hien_thi(ma), "thung": thung}
            moc = doc_ngay(gio)
            k = chuan(ma)
            khop = []
            if k in gop:
                for con in gop[k]:
                    khop += [(h, "gop", None) for h, _ in khop_co_ban(con, moc)]
            elif k in manh:
                manh_da_len.add(k)
                goc, gio_rp, _ = manh[k]
                nguon = goc or _re_manh.fullmatch(k).group(1)
                khop = [(h, "tach", gio_rp) for h, _ in tim_goc(nguon, moc)]
            if not khop:
                khop = [(h, c, None) for h, c in khop_co_ban(ma, moc)]
            if not khop and hana_tabs:
                khop = [(h, c, None) for h, c in khop_hana()(ma, moc)]
                for h, _, _ in khop:
                    h.repack = h.repack or gio_repack_ma.get(k, "")
            if not khop:
                e["repack"] = gio_repack_ma.get(k, "")
                khong_scan.append(e)
                continue
            for h, cach, gio_rp in khop:
                h.chuyen.append((e, cach, gio_rp))

    # Kiện tách có trong REPACK mà chưa có trong tab chuyến nào -> một dòng "Chưa xếp chuyến" của tracking gốc
    # (số kiện tách = số dòng "-n" trong REPACK, không phải số kiện đã lên chuyến).
    # Không thấy tracking gốc ở đâu -> dòng riêng không tracking, Note "Tách, không có tracking gốc trong kho".
    # Mã gốc của kiện tách có trên tab chuyến (dòng khớp thường) = kho để nguyên nhãn gốc cho 1 kiện:
    # lấp vào kiện thiếu số nhỏ nhất (chuyến/thùng/ngày đóng theo dòng mã gốc), Note NHAN_GOC (chốt 05/12/2026).
    manh_chua_xep, manh_khong_goc, mo_coi, lap_nhan_goc = 0, [], [], []
    thieu = {}                                  # h.id -> (h, [(số kiện, giờ repack, mã kiện)])
    for k, (goc, gio_rp, ma) in manh.items():
        if k in manh_da_len:
            continue
        khop = tim_goc(goc or _re_manh.fullmatch(k).group(1), doc_ngay(gio_rp))
        if not khop:
            manh_chua_xep += 1
            manh_khong_goc.append(ma)
            mo_coi.append({"tracking": "", "note": TACH_KHONG_GOC, "ngay_ve_kho": "", "tracking_doi": "", "kho": "",
                           "chuyen": CHUA_XEP, "ngay_dong": "", "track_dong": hien_thi(ma), "repack1": gio_rp,
                           "repack2": "", "thung": "", "noname": "", "mau": "chua_xep", "cach_khop": "tach"})
            continue
        for h, _ in khop:
            thieu.setdefault(h.id, (h, []))[1].append((int(_re_manh.fullmatch(k).group(2)), gio_rp, ma))
    for h, ds in thieu.values():
        goc_len = [x for x in h.chuyen if x[1] != "tach" and x[0]["chuyen"] != CHUA_XEP]
        for _, gio_rp, ma in sorted(ds, key=lambda t: t[0]):
            if goc_len:
                x = goc_len.pop(0)
                h.chuyen.remove(x)
                h.chuyen.append((dict(x[0], track_dong=hien_thi(ma), note=NHAN_GOC), "tach", gio_rp))
                lap_nhan_goc.append(f"{hien_thi(ma)} ← {x[0]['chuyen']} {x[0]['thung']}".strip())
            else:
                manh_chua_xep += 1
                h.chuyen.append(({"chuyen": CHUA_XEP, "ngay_dong": "", "gio_tren": False, "track_dong": hien_thi(ma),
                                  "thung": ""}, "tach", gio_rp))

    hang += [h for h in hana if h.chuyen]       # chỉ đưa hàng Hana đã lên chuyến Jen vào bảng
    hang += [h for h in goc_nn if h.chuyen]     # tracking gốc của kiện tách tìm thấy ở noname

    # 4. noname
    gan_noname(hang, noname_rows)

    # 5. Dựng bảng
    xa = dt.datetime(9999, 1, 1)
    hang.sort(key=lambda h: (h.ngay_dt or xa, h.id))
    ra = []
    for h in hang:
        def thu_tu(x):
            m = _re_manh.fullmatch(chuan(x[0]["track_dong"])) if x[1] == "tach" else None
            return (int(m.group(2)) if m else 0, doc_ngay(x[0]["ngay_dong"]) or xa)
        ds = sorted(h.chuyen, key=thu_tu) or [(None, "", None)]
        for e, cach, gio_rp in ds:
            mau = []
            if e is None or e["chuyen"] == CHUA_XEP:
                mau.append("chua_xep")
            elif h.ghi_chu:
                mau.append("hana")
            elif cach != "khop" or h.doi:
                mau.append("xanh")
            if e and e["gio_tren"]:
                mau.append("gio_tren")
            note = h.ghi_chu or (e or {}).get("note") or {"tach": "Tách", "gop": "Gộp", "wm": "wm"}.get(cach, "")
            if not note:
                ns = []
                kh = h.khoa | h.khoa_doi
                if (e is None or e["chuyen"] == CHUA_XEP) and (h.kho.strip() == "7939" or kh & khoa_7939):
                    ns.append(TRI_DA_SCAN)               # hàng 7939 Trí đã scan, chưa đóng chuyến
                    if giao_dau and h.ngay_dt and h.ngay_dt >= giao_dau and not kh & giao_tri:
                        ns.append(KHONG_GHI_GIAO)
                if h.ma_ngan:
                    ns.append(f"Trí scan {h.ma_ngan}")
                note = "; ".join(ns)
            dong = {
                "tracking": h.tracking,
                "note": note,
                "ngay_ve_kho": h.ngay, "tracking_doi": h.doi, "kho": h.kho,
                "chuyen": e["chuyen"] if e else CHUA_XEP, "ngay_dong": e["ngay_dong"] if e else "",
                "track_dong": e["track_dong"] if e else "", "repack1": gio_rp or h.repack, "repack2": "",
                "thung": e["thung"] if e else "", "noname": h.noname, "mau": " ".join(mau), "cach_khop": cach,
            }
            ra.append(dong)
            if h.doi:
                ra.append({**dong, "tracking": h.doi, "tracking_doi": "",
                           "note": f"Tracking đổi của {h.tracking}"})
    ra += mo_coi                                # kiện tách không có tracking gốc ở đâu
    for e in sorted(khong_scan, key=lambda e: doc_ngay(e["ngay_dong"]) or xa):
        ra.append({"tracking": "", "note": KHONG_SCAN, "ngay_ve_kho": "", "tracking_doi": "", "kho": "",
                   "chuyen": e["chuyen"], "ngay_dong": e["ngay_dong"], "track_dong": e["track_dong"],
                   "repack1": e["repack"], "repack2": "", "thung": e["thung"], "noname": "",
                   "mau": "khong_scan" + (" gio_tren" if e["gio_tren"] else ""), "cach_khop": ""})

    tk = {
        "tab_kho": tab_kho, "tab_repack": tab_repack, "tab_chuyen": tab_chuyen,
        "hang_kho": len(hang), "dong_ra": len(ra),
        "chua_xep": sum(1 for r in ra if r["chuyen"] == CHUA_XEP),
        "khong_scan": len(khong_scan),
        "hana": sum(1 for h in hana if h.chuyen),
        "nhom_gop": len(gop), "manh_tach": len(manh),
        "manh_chua_xep": manh_chua_xep, "manh_khong_goc": manh_khong_goc[:50],
        "lap_nhan_goc": len(lap_nhan_goc), "lap_nhan_goc_ds": lap_nhan_goc[:50],
        "noi_ma_ngan": so_noi,
    }
    return ra, tk
