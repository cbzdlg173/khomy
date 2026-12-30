"""Tự up web tracking.fastexpress.com.vn sau mỗi lần đọc nguồn (18/12/2026).

Chênh lệch (không lọc theo ngày), nguồn = ket_qua (Jen + 7939, không tính file Hàng về VN):
- ve_kho:    mã đầy đủ chưa có web_upload loai=ve_kho. NgayVeKho = ngày sớm nhất (về kho / repack / đóng chuyến),
             không có ngày -> ngày phát hiện (hôm nay).
- dong_hang: mã đầy đủ đã có chuyến thật (không phải "Chưa xếp chuyến" / "Đã giao Jen"), chưa có web_upload
             loai=dong_hang (kể cả mã "Không scan"). NgayDongHang = ngày đóng sớm nhất, Chuyen = chuyến của lượt đó.
- Mã: cột tracking (kiện tách -> mã gốc; tracking đổi là dòng riêng), dòng "Không scan" lấy track_dong, + cột tracking đổi.
  Cột tracking chỉ là đuôi số (khớp đuôi / vét đuôi, vd 906222) mà dòng có chuyến -> up thêm track_dong (mã đủ, 30/12/2026).
  Bỏ: số thùng / mã gộp / đuôi (toàn số ≤ 8), kiện tách không có mã gốc (123456-3).
  "Cần xem" (không up, ghi tab 1 lần): ký tự ngoài chữ/số/-, không có chữ số, hoặc ngắn < 8 ký tự (X76284, HANNA-4…).
- NONAME: chỉ xét khi KHOMY_UPWEB_NONAME=1 (tab TAB_NONAME, ve_kho).
Web gộp theo Tracking: up lại = ghi đè dòng cũ -> không bao giờ up lại mã đã có trong web_upload.

Lệnh:  python -m khomy.up_web                  chạy 1 lần (như sau ingest)
       python -m khomy.up_web seed-baseline    ghi mọi mã hiện có vào web_upload (BASELINE), không up
       python -m khomy.up_web xoa-tu-ngay 2026-12-17   (chỉ DRY_RUN) bỏ BASELINE có ngày >= mốc, để thử
       python -m khomy.up_web kiem-tra-web <mã>        đăng nhập + tìm mã trên web (chỉ đọc)
"""
import datetime as dt
import json
import logging
import os
import re
import sys

from . import config
from .xu_ly_jen import CHUA_XEP, chuan, doc_ngay, hien_thi
from .xu_ly_7939 import GIAO_JEN

log = logging.getLogger("khomy.up_web")
VN = dt.timezone(dt.timedelta(hours=7))
BASELINE = "BASELINE"
TEN_LOAI = {"ve_kho": "Về kho", "dong_hang": "Đóng hàng", "can_xem": "Cần xem"}
_HOP_LE = re.compile(r"^[A-Za-z0-9-]+$")
_TACH = re.compile(r"^\d{1,8}-\d{1,3}$")


# ---------------------------------------------------------------- tính mã
def phan_loai(raw):
    """-> (hiển thị, khóa, lý do cần xem | None) ; hiển thị '' = bỏ qua."""
    m = hien_thi(raw)
    if not m:
        return "", "", None
    if m.isdigit() and len(m) <= 8 or _TACH.match(m):
        return "", "", None                            # số thùng / mã gộp / đuôi / kiện tách không gốc
    if not _HOP_LE.match(m):
        return m, m.upper(), "ký tự lạ"
    if not any(c.isdigit() for c in m):
        return m, m.upper(), "không có chữ số"
    if len(m) < 8:
        return m, m.upper(), "mã ngắn"
    return m, chuan(m), None


def _ngay_dung(d, han):
    return d if d and d <= han else None


def _chuyen_that(c):
    return bool(c) and c != CHUA_XEP and not c.startswith(GIAO_JEN)


def tinh_ma(conn, hom_nay=None):
    """-> (ma, can_xem). ma: {khóa: {tracking, ve_ngay, dong_ngay, chuyen, co_chuyen}};
          can_xem: {khóa: {tracking, ly_do, chuyen}}."""
    hom_nay = hom_nay or dt.datetime.now(VN).date()
    han = hom_nay + dt.timedelta(days=1)                # ngày nhập sai (năm 2062…) bỏ qua
    ma, can_xem = {}, {}
    with conn.cursor() as cur:
        cur.execute("""SELECT k.tracking, k.track_dong, k.tracking_doi, k.chuyen, k.repack1,
                              k.ve_kho_ngay, k.dong_ngay
                       FROM ket_qua k JOIN nguon n ON n.id = k.nguon_id
                       WHERE n.kieu IN ('JEN', 'HANA') ORDER BY k.nguon_id, k.stt""")
        rows = cur.fetchall()

    def la_duoi(raw):                                   # cột tracking chỉ là đuôi số (906222, 9886262…)
        m = hien_thi(raw)
        return m.isdigit() and len(m) <= 8

    def them(raw, ve, dong, chuyen):
        hien, khoa, ly_do = phan_loai(raw)
        if not hien:
            return
        if ly_do:
            can_xem.setdefault(khoa, {"tracking": hien, "ly_do": ly_do, "chuyen": chuyen})
            return
        r = ma.setdefault(khoa, {"tracking": hien, "ve_ngay": None, "dong_ngay": None, "chuyen": "", "co_chuyen": False})
        cac = [d for d in (ve, dong) if d]
        if cac and (r["ve_ngay"] is None or min(cac) < r["ve_ngay"]):
            r["ve_ngay"] = min(cac)
        if _chuyen_that(chuyen):
            if not r["co_chuyen"] or (dong and (r["dong_ngay"] is None or dong < r["dong_ngay"])):
                r.update(co_chuyen=True, chuyen=chuyen, dong_ngay=dong or r["dong_ngay"])

    for tracking, track_dong, tracking_doi, chuyen, repack1, ve_ngay, dong_ngay in rows:
        rp = doc_ngay(repack1)
        cac_ve = [d for d in (_ngay_dung(ve_ngay, han), _ngay_dung(rp.date() if rp else None, han)) if d]
        ve = min(cac_ve) if cac_ve else None
        dong = _ngay_dung(dong_ngay, han)
        them(tracking or track_dong, ve, dong, chuyen)
        if tracking and la_duoi(tracking) and _chuyen_that(chuyen) and not la_duoi(track_dong):
            them(track_dong, ve, dong, chuyen)          # khớp đuôi (vét đuôi…): up mã đủ ở tab chuyến (30/12/2026)
        for doi in re.split(r"[,;\n]+", tracking_doi or ""):
            them(doi, ve, dong, chuyen)

    if config.UPWEB_NONAME:
        from .xu_ly import TAB_NONAME
        with conn.cursor() as cur:
            cur.execute("""SELECT d.o FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
                           WHERE n.bat AND n.kieu = 'NONAME' AND upper(trim(d.tab)) = ANY(%s)""", (TAB_NONAME,))
            for (o,) in cur.fetchall():
                d = doc_ngay(o[0] if o else "")
                for raw in o[1:3]:
                    them(raw, _ngay_dung(d.date() if d else None, han), None, "")
    return ma, can_xem


def chenh_lech(conn, hom_nay=None):
    """-> (ve_kho, dong_hang, can_xem) mã chưa có trong web_upload / web_upload_can_xem."""
    hom_nay = hom_nay or dt.datetime.now(VN).date()
    ma, cx = tinh_ma(conn, hom_nay)
    with conn.cursor() as cur:
        cur.execute("SELECT upper(tracking), loai FROM web_upload")
        da = set(cur.fetchall())
        cur.execute("SELECT upper(tracking) FROM web_upload_can_xem")
        da_cx = {r[0] for r in cur.fetchall()}
    ve = [{"tracking": r["tracking"], "ngay": r["ve_ngay"] or hom_nay, "chuyen": ""}
          for k, r in ma.items() if (k, "ve_kho") not in da and (r["tracking"].upper(), "ve_kho") not in da]
    dong = [{"tracking": r["tracking"], "ngay": r["dong_ngay"] or hom_nay, "chuyen": r["chuyen"]}
            for k, r in ma.items() if r["co_chuyen"]
            and (k, "dong_hang") not in da and (r["tracking"].upper(), "dong_hang") not in da]
    can = [{"tracking": r["tracking"], "ly_do": r["ly_do"], "chuyen": r["chuyen"]}
           for k, r in cx.items() if k not in da_cx]
    ve.sort(key=lambda r: (r["ngay"], r["tracking"]))
    dong.sort(key=lambda r: (r["ngay"], r["tracking"]))
    return ve, dong, can


def seed_baseline(conn):
    """Ghi mọi mã hiện có (ngày thật, không có ngày = NULL), không up. Chạy 1 lần lúc bật tính năng."""
    ma, cx = tinh_ma(conn)
    with conn.cursor() as cur:
        for r in ma.values():
            cur.execute("""INSERT INTO web_upload (tracking, loai, ngay, chuyen, file_name)
                           VALUES (%s, 've_kho', %s, '', %s) ON CONFLICT DO NOTHING""",
                        (r["tracking"], r["ve_ngay"], BASELINE))
            if r["co_chuyen"]:
                cur.execute("""INSERT INTO web_upload (tracking, loai, ngay, chuyen, file_name)
                               VALUES (%s, 'dong_hang', %s, %s, %s) ON CONFLICT DO NOTHING""",
                            (r["tracking"], r["dong_ngay"], r["chuyen"], BASELINE))
        for r in cx.values():
            cur.execute("""INSERT INTO web_upload_can_xem (tracking, ly_do, chuyen, file_name)
                           VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                        (r["tracking"], r["ly_do"], r["chuyen"], BASELINE))
        cur.execute("SELECT loai, count(*) FROM web_upload WHERE file_name = %s GROUP BY 1", (BASELINE,))
        dem = dict(cur.fetchall())
        cur.execute("SELECT count(*) FROM web_upload_can_xem WHERE file_name = %s", (BASELINE,))
        dem["can_xem"] = cur.fetchone()[0]
    conn.commit()
    return dem


# ---------------------------------------------------------------- file
def tao_file(ds, loai, duong_dan):
    """Đúng mẫu web: dòng 1 tiêu đề, dòng 2 trống, dữ liệu từ dòng 3, mọi ô text, ngày dd/mm/yyyy.
    Phải ghi bằng XlsxWriter (sharedStrings); openpyxl (inlineStr) web nhận nhưng không đọc được dòng nào."""
    import xlsxwriter
    tieu_de = (["Tracking", "Note", "NgayVeKho"] if loai == "ve_kho"
               else ["Tracking", "Note", "NgayDongHang", "Chuyen", "DuKienNgayVe"])
    wb = xlsxwriter.Workbook(duong_dan, {"strings_to_numbers": False, "strings_to_formulas": False,
                                         "strings_to_urls": False})
    ws = wb.add_worksheet("Sheet1")
    txt = wb.add_format({"num_format": "@"})
    ws.set_column(0, len(tieu_de) - 1, 22, txt)
    for c, t in enumerate(tieu_de):
        ws.write_string(0, c, t, txt)
    for i, r in enumerate(ds, 2):
        o = [r["tracking"], "", r["ngay"].strftime("%d/%m/%Y")]
        if loai == "dong_hang":
            o += [r["chuyen"], ""]
        for c, v in enumerate(o):
            if v:
                ws.write_string(i, c, v, txt)
    wb.close()


# ---------------------------------------------------------------- web
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def _inputs(html):
    out = {}
    for tag in re.findall(r"<input\b[^>]*>", html, re.I):
        n = re.search(r'\bname\s*=\s*["\']([^"\']+)', tag)
        v = re.search(r'\bvalue\s*=\s*["\']([^"\']*)', tag)
        if n:
            out[n.group(1)] = v.group(1) if v else ""
    return out


def _form(d):
    return {k: (None, v) for k, v in d.items()}      # ép multipart/form-data


def dang_nhap():
    import requests
    with open(config.UPWEB_TAI_KHOAN) as f:
        tk = json.load(f)
    s = requests.Session()
    s.headers["User-Agent"] = _UA
    r = s.get(f"{config.UPWEB_URL}/login.php", timeout=60)
    r.raise_for_status()
    inp = _inputs(r.text)
    u = next((k for k in inp if k.startswith("dXNlcnMjJHVzZXJfbmFtZ")), None)
    p = next((k for k in inp if k.startswith("dXNlcnMjJHBhc3N3b3Jk")), None)
    if not (u and p and inp.get("pdocrud_instance")):
        raise RuntimeError("login.php: không thấy pdocrud_instance / trường user, pass")
    r = s.post(f"{config.UPWEB_URL}/script/pdocrud.php", timeout=60, files=_form({
        u: tk["user"], p: tk["pass"], "pdocrud_instance": inp["pdocrud_instance"],
        "pdocrud_data[action]": "selectform"}))
    r.raise_for_status()
    try:
        j = r.json()
    except ValueError:
        raise RuntimeError(f"đăng nhập: phản hồi không phải JSON ({r.text[:100]!r})")
    if j.get("error"):
        raise RuntimeError(f"đăng nhập lỗi: {j.get('error')}")
    return s


def up_file(s, duong_dan):
    with open(duong_dan, "rb") as f:
        r = s.post(f"{config.UPWEB_URL}/index.php", timeout=180, allow_redirects=False, files={
            "file_tracking": (os.path.basename(duong_dan), f,
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    if r.status_code != 302:
        raise RuntimeError(f"up {os.path.basename(duong_dan)}: HTTP {r.status_code} (mong đợi 302)")


def tim_ma(s, ma):
    """Tìm mã qua ô search (pdocrud_search_input) của index.php; True nếu kết quả có mã."""
    h = s.get(f"{config.UPWEB_URL}/index.php", timeout=60).text
    inst = (re.search(r'data-objkey\s*=\s*["\']([^"\']+)', h) or
            re.search(r'name=["\']pdocrud_instance["\'][^>]*value=["\']([^"\']+)', h))
    if not inst:
        raise RuntimeError("index.php: không thấy instance của bảng (data-objkey)")
    cot = re.search(r'class=["\'][^"\']*pdocrud_search_cols[^"\']*["\'][^>]*>\s*<option[^>]*value=["\']([^"\']*)', h)
    r = s.post(f"{config.UPWEB_URL}/script/pdocrud.php", timeout=60, data={
        "pdocrud_instance": inst.group(1), "pdocrud_data[action]": "search",
        "pdocrud_data[search_col]": cot.group(1) if cot else "all", "pdocrud_data[search_text]": ma})
    r.raise_for_status()
    return ma.upper() in r.text.upper()


# ---------------------------------------------------------------- tab Up web
KHOA = "khomy: tab Up web (chỉ chủ file + bot sửa)"
TIEU_DE_TAB = ["Giờ up", "Loại", "Tracking", "Ngày", "Chuyến", "File"]


def ghi_tab(conn, dong_moi, bay, ket_qua):
    """Chèn dòng mới lên đầu (dưới tiêu đề), G1 tổng mã đã up hôm nay, G2 giờ chạy + kết quả."""
    from .ghi_chua_xep import _bot
    from .sheets import _a1, _goi
    sid, tab = config.CHUA_XEP_SHEET, config.UPWEB_TAB
    if not (sid and tab):
        return
    svc, bot = _bot()
    meta = _goi(svc.get(spreadsheetId=sid, fields="sheets(properties(sheetId,title,gridProperties),protectedRanges)"))
    sh = next((x for x in meta["sheets"] if x["properties"]["title"] == tab), None)
    if sh is None:
        r = _goi(svc.batchUpdate(spreadsheetId=sid, body={"requests": [{"addSheet": {"properties": {"title": tab}}}]}))
        sh = {"properties": r["replies"][0]["addSheet"]["properties"], "protectedRanges": []}
        _goi(svc.values().update(spreadsheetId=sid, range=_a1(tab, "A1:F1"), valueInputOption="RAW",
                                 body={"values": [TIEU_DE_TAB]}))
    id_tab = sh["properties"]["sheetId"]
    yc = []
    if dong_moi:
        yc.append({"insertDimension": {"range": {"sheetId": id_tab, "dimension": "ROWS", "startIndex": 1,
                                                 "endIndex": 1 + len(dong_moi)}, "inheritFromBefore": False}})
    if not any(p.get("description") == KHOA for p in sh.get("protectedRanges", [])):
        yc.append({"addProtectedRange": {"protectedRange": {
            "range": {"sheetId": id_tab}, "description": KHOA, "warningOnly": False, "editors": {"users": [bot]}}}})
    if yc:
        _goi(svc.batchUpdate(spreadsheetId=sid, body={"requests": yc}))
    with conn.cursor() as cur:
        dau_ngay = dt.datetime.combine(bay.date(), dt.time(), VN)
        cur.execute("""SELECT count(DISTINCT upper(tracking)) FROM web_upload
                       WHERE file_name <> %s AND uploaded_at >= %s""", (BASELINE, dau_ngay))
        hom_nay = cur.fetchone()[0]
    thu = " (dry-run)" if config.UPWEB_DRY_RUN else ""
    _goi(svc.values().batchClear(spreadsheetId=sid, body={"ranges": [_a1(tab, "G1:G")]}))
    data = [{"range": _a1(tab, "G1:G2"), "values": [[f"Đã up hôm nay{thu}: {hom_nay} mã"],
                                                    [f"Chạy lúc {bay:%d/%m/%Y %H:%M}: {ket_qua}"]]}]
    if dong_moi:
        data.append({"range": _a1(tab, f"A2:F{len(dong_moi) + 1}"), "values": dong_moi})
    _goi(svc.values().batchUpdate(spreadsheetId=sid, body={"valueInputOption": "RAW", "data": data}))


# ---------------------------------------------------------------- chạy
def _ghi_web_upload(conn, ds, loai, ten_file, bay):
    with conn.cursor() as cur:
        for r in ds:
            cur.execute("""INSERT INTO web_upload (tracking, loai, ngay, chuyen, uploaded_at, file_name)
                           VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                        (r["tracking"], loai, r["ngay"], r["chuyen"], bay, ten_file))
    conn.commit()


def chay(conn, bay=None):
    bay = bay or dt.datetime.now(VN)
    ve, dong, can = chenh_lech(conn, bay.date())
    dry = config.UPWEB_DRY_RUN
    thu_muc = config.UPWEB_THU_MUC
    tep, loi, da_up = {}, [], {}
    for loai, ds in (("ve_kho", ve), ("dong_hang", dong)):
        if ds:
            os.makedirs(thu_muc, exist_ok=True)
            p = os.path.join(thu_muc, f"{bay:%Y%m%d_%H%M}_{'vekho' if loai == 've_kho' else 'donghang'}.xlsx")
            tao_file(ds, loai, p)
            tep[loai] = p

    if tep and not dry:
        try:
            s = dang_nhap()
            for loai, ds in (("ve_kho", ve), ("dong_hang", dong)):     # về kho trước, đóng hàng sau
                if loai not in tep:
                    continue
                up_file(s, tep[loai])
                mau = [ds[0]["tracking"]] + ([ds[-1]["tracking"]] if len(ds) > 1 else [])
                thieu = [m for m in mau if not tim_ma(s, m)]
                if thieu:
                    loi.append(f"{TEN_LOAI[loai]}: up xong nhưng không tìm thấy {', '.join(thieu)} – lần sau thử lại")
                else:
                    da_up[loai] = ds
        except Exception as e:
            log.exception("Up web lỗi")
            loi.append(f"{e}"[:300])
    elif dry:
        da_up = {k: v for k, v in (("ve_kho", ve), ("dong_hang", dong)) if k in tep}   # staging: coi như đã up

    dong_tab = []
    for loai in ("ve_kho", "dong_hang"):
        if loai in da_up:
            ten = os.path.basename(tep[loai]) + (" (dry-run)" if dry else "")
            _ghi_web_upload(conn, da_up[loai], loai, ten, bay)
            dong_tab += [[f"{bay:%d/%m/%Y %H:%M}", TEN_LOAI[loai], r["tracking"], r["ngay"].strftime("%d/%m/%Y"),
                          r["chuyen"], ten] for r in da_up[loai]]
    if can:
        with conn.cursor() as cur:
            for r in can:
                cur.execute("""INSERT INTO web_upload_can_xem (tracking, ly_do, chuyen, thay_luc)
                               VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                            (r["tracking"], r["ly_do"], r["chuyen"], bay))
        conn.commit()
        dong_tab += [[f"{bay:%d/%m/%Y %H:%M}", TEN_LOAI["can_xem"], r["tracking"], "", r["chuyen"], r["ly_do"]]
                     for r in can]

    ket_qua = ("lỗi: " + " | ".join(loi)) if loi else ("OK" if tep or can else "không có mã mới")
    tom_tat = (f"Up web{' (dry-run)' if dry else ''}: về kho {len(ve)}, đóng hàng {len(dong)}, "
               f"cần xem {len(can)} – {ket_qua}")
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO web_upload_lan (luc, dry_run, ket_qua, so_ve_kho, so_dong, so_can_xem,
                                                   file_ve_kho, file_dong, ghi_chu)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (bay, dry, "lỗi" if loi else "OK", len(ve), len(dong), len(can),
                     tep.get("ve_kho"), tep.get("dong_hang"), tom_tat))
    conn.commit()
    try:
        ghi_tab(conn, dong_tab, bay, ("lỗi" if loi else "OK") + (" (dry-run)" if dry else ""))
    except Exception as e:
        conn.rollback()
        log.exception("Ghi tab Up web lỗi")
        tom_tat += f" | ghi tab lỗi: {e}"[:200]
    log.info(tom_tat)
    return {"ve_kho": ve, "dong_hang": dong, "can_xem": can, "file": tep, "loi": loi, "tom_tat": tom_tat}


def chay_an_toan(conn):
    """Gọi cuối khomy.ingest. Không bật (KHOMY_UPWEB_URL trống) -> None. Lỗi -> chuỗi (không ném ra ngoài)."""
    if not config.UPWEB_URL:
        return None
    try:
        return chay(conn)["tom_tat"]
    except Exception as e:
        conn.rollback()
        log.exception("Up web lỗi")
        return f"Up web: lỗi {e}"[:500]


def main(argv=None):
    from . import db
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conn = db.ket_noi()
    lenh = argv[0] if argv else "chay"
    if lenh == "seed-baseline":
        print("BASELINE:", seed_baseline(conn))
    elif lenh == "xoa-tu-ngay":
        if not config.UPWEB_DRY_RUN:
            sys.exit("xoa-tu-ngay chỉ dùng khi KHOMY_UPWEB_DRY_RUN=1 (staging)")
        moc = dt.date.fromisoformat(argv[1])
        with conn.cursor() as cur:
            cur.execute("DELETE FROM web_upload WHERE file_name = %s AND ngay >= %s", (BASELINE, moc))
            print("Bỏ khỏi web_upload:", cur.rowcount)
        conn.commit()
    elif lenh == "kiem-tra-web":
        s = dang_nhap()
        print("Đăng nhập OK")
        for m in argv[1:]:
            print(m, "thấy" if tim_ma(s, m) else "KHÔNG thấy")
    elif lenh == "chay":
        kq = chay(conn)
        print(kq["tom_tat"])
        for k, p in kq["file"].items():
            print(k, p)
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
