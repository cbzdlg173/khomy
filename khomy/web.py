"""Giao diện web xem dữ liệu và quản lý nguồn.

Chạy:  venv/bin/python -m khomy.web     (địa chỉ nghe KHOMY_WEB_HOST, mặc định 127.0.0.1; cổng KHOMY_WEB_PORT, mặc định 8091)
Mở:    prod công khai http://<VPS>:8092 (KHOMY_WEB_HOST=0.0.0.0); staging qua SSH tunnel http://localhost:8091
"""
import base64
import datetime as dt
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import config, nguon as ng, tra as tra_cuu
from .xu_ly_7939 import KHO_GIAO_JEN

STATIC = Path(__file__).parent / "static"
GOC = Path(__file__).resolve().parent.parent
WEB_USER = os.environ.get("KHOMY_WEB_USER", "admin")
WEB_PASSWORD = os.environ.get("KHOMY_WEB_PASSWORD", "")
VN = dt.timezone(dt.timedelta(hours=7))


# ---------- truy vấn ----------
def _ket_noi():
    import psycopg
    return psycopg.connect(config.DATABASE_URL, autocommit=True)


def q(sql, params=(), mot=False):
    """Chạy SQL, trả về list dict (hoặc 1 dict nếu mot=True). Có thể thay bằng hàm khác khi test."""
    with _ket_noi() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        if cur.description is None:
            return None
        cols = [c.name for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return (rows[0] if rows else None) if mot else rows


def _json(x):
    def conv(v):
        if isinstance(v, (dt.datetime, dt.date)):
            return v.isoformat()
        if isinstance(v, dt.timedelta):
            return v.total_seconds()
        if isinstance(v, list):
            return [conv(i) for i in v]
        if isinstance(v, dict):
            return {k: conv(i) for k, i in v.items()}
        return v
    return JSONResponse(conv(x))


def _loi(msg, code=400):
    return JSONResponse({"loi": msg}, status_code=code)


TRANG = 100


def _trang(req):
    try:
        return max(1, int(req.query_params.get("trang", 1)))
    except ValueError:
        return 1


# ---------- đăng nhập ----------
class DangNhap(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.url.path == "/api/tra":          # dùng API key, tự kiểm tra trong route
            return await call_next(request)
        if not WEB_PASSWORD:
            return Response("Chưa đặt KHOMY_WEB_PASSWORD trong .env", status_code=500)
        h = request.headers.get("authorization", "")
        if h.startswith("Basic "):
            try:
                u, _, p = base64.b64decode(h[6:]).decode("utf-8").partition(":")
                if secrets.compare_digest(u, WEB_USER) and secrets.compare_digest(p, WEB_PASSWORD):
                    return await call_next(request)
            except Exception:
                pass
        return Response("Cần đăng nhập", status_code=401, headers={"WWW-Authenticate": 'Basic realm="khomy"'})


# ---------- trang ----------
async def trang_chu(req):
    return FileResponse(STATIC / "index.html")


async def tong_quan(req):
    """Đầu trang (lần đọc gần nhất + lỗi) và thẻ các nguồn đang bật kèm danh sách ngày scan."""
    from . import tong_quan as tq
    lan = q("""SELECT id, bat_dau, ket_thuc, trang_thai, ghi_chu FROM lan_chay ORDER BY id DESC LIMIT 1""", mot=True)
    loi = q("""SELECT n.ten, t.tab, t.ket_qua FROM lan_chay_tab t JOIN nguon n ON n.id = t.nguon_id
               WHERE t.lan_chay_id = (SELECT max(id) FROM lan_chay) AND t.ket_qua LIKE 'lỗi%%'""")
    nguon = q("""SELECT n.id, n.ten, n.kieu, coalesce(sum(t.so_dong), 0) AS so_dong, max(t.kiem_tra_luc) AS doc_luc
                 FROM nguon n LEFT JOIN raw_tab t ON t.nguon_id = n.id
                 WHERE n.bat GROUP BY n.id
                 ORDER BY array_position(ARRAY['HANA','JEN','NONAME','VN'], n.kieu), n.id""")
    with _ket_noi() as conn:
        for n in nguon:
            n["ngay"] = tq.theo_ngay(tq.dong_scan(conn, n["id"], n["kieu"])) if n["kieu"] in tq.TACH else None
    return _json({"lan_chay": lan, "loi": loi, "nguon": nguon})


def _excel(ten, tieu_de, rows, rong):
    """Trả file Excel: tiêu đề in đậm, cố định dòng đầu."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook(); ws = wb.active
    ws.append(tieu_de)
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.freeze_panes = "A2"
    for r in rows:
        ws.append(r)
    for i, w in enumerate(rong):
        ws.column_dimensions[chr(65 + i)].width = w
    buf = io.BytesIO(); wb.save(buf)
    ten_file = "".join(ch if ch.isalnum() else "_" for ch in ten) + ".xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{ten_file}"'})


async def tq_scan(req):
    """Các dòng scan của một nguồn trong một ngày (?nguon_id=&ngay=YYYY-MM-DD[&tai=1])."""
    from . import tong_quan as tq
    nid = int(req.query_params.get("nguon_id", 0))
    try:
        ngay = dt.date.fromisoformat(req.query_params.get("ngay", ""))
    except ValueError:
        return _loi("Ngày không đúng dạng")
    n = q("SELECT id, ten, kieu FROM nguon WHERE id = %s", (nid,), mot=True)
    if not n:
        return _loi("Không có nguồn này", 404)
    with _ket_noi() as conn:
        rows = [d for d in tq.dong_scan(conn, nid, n["kieu"]) if d["luc"].date() == ngay]
    if req.query_params.get("tai"):
        return _excel(f"{n['ten']}_{ngay:%Y%m%d}", ["Ngày scan", "Tracking", "Tracking phụ", "Sheet"],
                      [[d["ngay"], d["tracking"], d["phu"], d["sheet"]] for d in rows], (20, 38, 38, 16))
    return _json([{k: d[k] for k in ("ngay", "tracking", "phu", "sheet")} for d in rows])


TIEU_DE_CD = ["Tracking", "Tracking đổi", "NgayVeKho", "Kho", "Số ngày tồn", "Note", "repack 1", "Nguồn"]
TIEU_DE_VN = TIEU_DE_CD + ["Ngày về VN", "Chuyến VN"]


def _chua_dong():
    """Dòng chưa đóng chuyến của mọi nguồn JEN và 7939 (HANA) đang bật, tồn lâu nhất lên đầu.
    Trả (chưa về VN, đã về VN): mã có trong file "Hàng về VN" (ve_vn, đúng mã) tách sang danh sách thứ hai.
    Gồm cả hàng 7939 đã giao Jen mà Jen chưa scan (Kho "7939 → Jen"): tồn tính từ ngày giao (cột ngày đóng).
    Dòng không có NgayVeKho (vd kiện tách chưa có tracking gốc): tồn tính từ giờ repack 1 (nếu có)."""
    from . import ve_vn
    from .xu_ly_jen import doc_ngay
    ds = q("""SELECT k.tracking, k.tracking_doi, k.track_dong, k.ngay_ve_kho, k.kho,
                     CASE WHEN k.kho = %s THEN k.dong_ngay ELSE k.ve_kho_ngay END AS tu_ngay,
                     k.note, k.repack1, n.ten AS nguon
              FROM ket_qua k JOIN nguon n ON n.id = k.nguon_id
              WHERE n.bat AND n.kieu IN ('JEN', 'HANA')
                AND (k.chuyen = 'Chưa xếp chuyến' OR k.kho = %s)
                AND k.note NOT LIKE 'Tracking đổi của%%'
              ORDER BY n.kieu <> 'JEN', k.nguon_id, k.stt""", (KHO_GIAO_JEN, KHO_GIAO_JEN))
    with _ket_noi() as conn:
        vn = ve_vn.chi_muc(conn)
    hom_nay = dt.datetime.now(VN).date()
    for r in ds:
        tu = r.pop("tu_ngay")
        if tu is None and r["repack1"]:
            d = doc_ngay(r["repack1"])
            tu = d.date() if d else None
        r["_tu"] = tu
    ds.sort(key=lambda r: (r["_tu"] is None, r["_tu"] or hom_nay))  # sort ổn định: giữ thứ tự nguồn/stt
    chua, da = [], []
    for r in ds:
        tu = r.pop("_tu")
        v = ve_vn.tim(vn, r["tracking"], r["tracking_doi"], "" if r["tracking"] else r["track_dong"])
        h = {"tracking": r["tracking"], "tracking_doi": r["tracking_doi"],
             "ngay_ve_kho": r["ngay_ve_kho"], "kho": r["kho"], "so_ngay_ton": (hom_nay - tu).days if tu else None,
             "note": r["note"], "repack1": r["repack1"], "nguon": r["nguon"]}
        if v:
            da.append(h | {"ngay_ve_vn": f"{v[0]:%d/%m/%Y}" if v[0] else "", "chuyen_vn": v[1]})
        else:
            chua.append(h)
    return chua, da


async def tq_chua_dong(req):
    """Tracking chưa đóng chuyến, BỎ mã đã về VN (?tai=1 để tải Excel)."""
    rows = _chua_dong()[0]
    if req.query_params.get("tai"):
        return _excel(f"chua_dong_chuyen_{dt.datetime.now(VN):%Y%m%d}", TIEU_DE_CD,
                      [list(r.values()) for r in rows], (36, 36, 20, 11, 11, 24, 20, 16))
    return _json(rows)


async def tq_ve_vn_chua_scan(req):
    """Đã về VN nhưng kho chưa scan chuyến: dòng chưa đóng chuyến có mã trong file "Hàng về VN" (?tai=1 để tải Excel)."""
    rows = _chua_dong()[1]
    if req.query_params.get("tai"):
        return _excel(f"ve_vn_chua_scan_chuyen_{dt.datetime.now(VN):%Y%m%d}", TIEU_DE_VN,
                      [list(r.values()) for r in rows], (36, 36, 20, 11, 11, 24, 20, 16, 12, 16))
    return _json(rows)


async def ds_nguon(req):
    return _json(q("""SELECT id, ten, kieu, tai_khoan, bat, link, spreadsheet_id, tu_ngay, ghi_chu,
                             them_luc, luu_tru_luc, thay_bang FROM nguon ORDER BY bat DESC, id"""))


def _mo_file(sid):
    """Mở file bằng bot trước, không có quyền thì thử fastmuaho. Trả (tài khoản, tiêu đề, tabs) hoặc ném ValueError."""
    from .sheets import Sheets
    loi_cuoi = ""
    for tk in ("bot", "user"):
        try:
            tieu_de, tabs = Sheets(tk).danh_sach_tab(sid)
            return tk, tieu_de, tabs
        except Exception as e:
            s = str(e)
            if "404" in s:
                raise ValueError("Không tìm thấy file (link sai hoặc file đã bị xóa).")
            if not ("403" in s or "permission" in s.lower()):
                loi_cuoi = s
    if loi_cuoi:
        raise ValueError("Lỗi khi đọc file: " + loi_cuoi[:300])
    raise ValueError("Cả bot và fastmuaho đều chưa xem được file này. Chia sẻ file (quyền xem) cho "
                     "crawler-bot@crawl-real-estate.iam.gserviceaccount.com hoặc fastmuaho@gmail.com.")


async def kiem_tra_link(req):
    d = await req.json()
    sid = ng.id_tu_link(d.get("link"))
    if not sid:
        return _loi("Link không đúng dạng Google Sheet")
    try:
        tk, tieu_de, tabs = _mo_file(sid)
    except ValueError as e:
        return _loi(str(e))
    return _json({"spreadsheet_id": sid, "tieu_de": tieu_de, "so_tab": len(tabs), "tai_khoan": tk,
                  "dang_doc": _dang_doc(sid)})


def _dang_doc(sid):
    r = q("SELECT ten FROM nguon WHERE spreadsheet_id = %s AND bat", (sid,), mot=True)
    return r and r["ten"]


async def them_nguon(req):
    d = await req.json()
    sid = ng.id_tu_link(d.get("link"))
    ten = (d.get("ten") or "").strip()
    kieu = (d.get("kieu") or "").upper()
    if not sid:
        return _loi("Link không đúng dạng Google Sheet")
    if kieu not in ng.KIEU_HOP_LE:
        return _loi("Kiểu nguồn phải là một trong: " + ", ".join(ng.KIEU_HOP_LE))
    if not ten:
        return _loi("Chưa đặt tên nguồn")
    if q("SELECT 1 AS x FROM nguon WHERE ten = %s", (ten,), mot=True):
        return _loi("Tên nguồn đã có, đặt tên khác")
    if _dang_doc(sid):
        return _loi(f"File này đang được đọc ở nguồn “{_dang_doc(sid)}”")
    try:
        tk, _, _ = _mo_file(sid)
    except ValueError as e:
        return _loi(str(e))
    r = q("""INSERT INTO nguon (ten, kieu, spreadsheet_id, link, tai_khoan)
             VALUES (%s, %s, %s, %s, %s) RETURNING id""", (ten, kieu, sid, ng.link_chuan(sid), tk), mot=True)
    return _json(r)


async def sua_nguon(req):
    nid = int(req.path_params["id"])
    d = await req.json()
    cot, val = [], []
    if "bat" in d:
        cot.append("bat = %s"); val.append(bool(d["bat"]))
    if "ten" in d and d["ten"].strip():
        cot.append("ten = %s"); val.append(d["ten"].strip())
    if not cot:
        return _loi("Không có gì để sửa")
    q("UPDATE nguon SET " + ", ".join(cot) + " WHERE id = %s", (*val, nid))
    return _json({"ok": True})


async def doi_link(req):
    """Kho đổi sang file mới. Nguồn mới GIỮ TÊN CŨ (cùng kiểu, tài khoản tự dò);
    nguồn cũ đổi tên "<tên> (lưu trữ dd/mm/yyyy)", ngừng đọc nhưng giữ dữ liệu."""
    nid = int(req.path_params["id"])
    d = await req.json()
    cu = q("SELECT * FROM nguon WHERE id = %s", (nid,), mot=True)
    if not cu:
        return _loi("Không có nguồn này", 404)
    if not cu["bat"]:
        return _loi("Nguồn này đã lưu trữ, không đổi link được")
    sid = ng.id_tu_link(d.get("link"))
    if not sid:
        return _loi("Link không đúng dạng Google Sheet")
    if sid == cu["spreadsheet_id"]:
        return _loi("Link mới trùng với file đang dùng")
    if _dang_doc(sid):
        return _loi(f"File này đang được đọc ở nguồn “{_dang_doc(sid)}”")
    try:
        tk, tieu_de, _ = _mo_file(sid)
    except ValueError as e:
        return _loi(str(e))
    hom_nay = dt.datetime.now(VN).date()
    ten_cu = f"{cu['ten']} (lưu trữ {hom_nay:%d/%m/%Y})"
    i = 2
    while q("SELECT 1 AS x FROM nguon WHERE ten = %s", (ten_cu,), mot=True):
        ten_cu = f"{cu['ten']} (lưu trữ {hom_nay:%d/%m/%Y} #{i})"; i += 1
    with _ket_noi() as conn:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("UPDATE nguon SET ten = %s, bat = false, luu_tru_luc = now() WHERE id = %s", (ten_cu, nid))
            cur.execute("""INSERT INTO nguon (ten, kieu, spreadsheet_id, link, tai_khoan, tu_ngay, ghi_chu)
                           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                        (cu["ten"], cu["kieu"], sid, ng.link_chuan(sid), tk, cu["tu_ngay"], cu["ghi_chu"]))
            moi = cur.fetchone()[0]
            cur.execute("UPDATE nguon SET thay_bang = %s WHERE id = %s", (moi, nid))
    return _json({"id": moi, "ten": cu["ten"], "tieu_de": tieu_de, "ten_cu": ten_cu})


async def ds_tab(req):
    nid = int(req.query_params.get("nguon_id", 0))
    return _json(q("""SELECT tab, so_dong, so_cot, cap_nhat_luc, kiem_tra_luc FROM raw_tab
                      WHERE nguon_id = %s ORDER BY tab""", (nid,)))


async def ds_dong(req):
    nid = int(req.query_params.get("nguon_id", 0))
    tab = req.query_params.get("tab", "")
    tim = (req.query_params.get("q") or "").strip()
    p = _trang(req)
    dk, val = "nguon_id = %s AND tab = %s", [nid, tab]
    if tim:
        dk += " AND array_to_string(o, ' ') ILIKE %s"; val.append(f"%{tim}%")
    tong = q(f"SELECT count(*) AS n FROM raw_dong WHERE {dk}", val, mot=True)["n"]
    rows = q(f"""SELECT dong, o, lan_dau_thay FROM raw_dong WHERE {dk}
                 ORDER BY dong LIMIT {TRANG} OFFSET %s""", (*val, (p - 1) * TRANG))
    return _json({"tong": tong, "trang": p, "moi_trang": TRANG, "dong": rows})


async def tim_ma(req):
    """Tìm một mã trong toàn bộ dữ liệu thô + dòng đã xóa (tìm theo chuỗi con, không phân biệt hoa thường)."""
    tim = (req.query_params.get("q") or "").strip()
    if len(tim) < 4:
        return _loi("Nhập ít nhất 4 ký tự")
    con = q("""SELECT n.ten AS nguon, d.tab, d.dong, d.o, d.lan_dau_thay, n.bat
               FROM raw_dong d JOIN nguon n ON n.id = d.nguon_id
               WHERE array_to_string(d.o, ' ') ILIKE %s ORDER BY d.lan_dau_thay DESC LIMIT 200""", (f"%{tim}%",))
    xoa = q("""SELECT nguon_ten AS nguon, tab, dong, o, lan_dau_thay, xoa_luc, con_o_tab FROM dong_da_xoa
               WHERE array_to_string(o, ' ') ILIKE %s ORDER BY xoa_luc DESC LIMIT 200""", (f"%{tim}%",))
    return _json({"con": con, "da_xoa": xoa})


async def ds_da_xoa(req):
    nid = req.query_params.get("nguon_id")
    tim = (req.query_params.get("q") or "").strip()
    loai = req.query_params.get("loai", "")          # 'mat_han' = không còn ở tab nào
    p = _trang(req)
    dk, val = ["true"], []
    if nid:
        dk.append("nguon_id = %s"); val.append(int(nid))
    if tim:
        dk.append("array_to_string(o, ' ') ILIKE %s"); val.append(f"%{tim}%")
    if loai == "mat_han":
        dk.append("cardinality(con_o_tab) = 0")
    w = " AND ".join(dk)
    tong = q(f"SELECT count(*) AS n FROM dong_da_xoa WHERE {w}", val, mot=True)["n"]
    rows = q(f"""SELECT id, nguon_ten, tab, dong, o, ma, lan_dau_thay, xoa_luc, con_o_tab FROM dong_da_xoa
                 WHERE {w} ORDER BY xoa_luc DESC, id DESC LIMIT {TRANG} OFFSET %s""", (*val, (p - 1) * TRANG))
    return _json({"tong": tong, "trang": p, "moi_trang": TRANG, "dong": rows})


async def ds_lan_chay(req):
    return _json(q("""SELECT id, bat_dau, ket_thuc, extract(epoch FROM ket_thuc - bat_dau)::int AS thoi_gian, trang_thai, ghi_chu
                      FROM lan_chay ORDER BY id DESC LIMIT 60"""))


async def chi_tiet_lan_chay(req):
    rid = int(req.path_params["id"])
    return _json(q("""SELECT n.ten AS nguon, t.tab, t.so_dong, t.thay_doi, t.ket_qua
                      FROM lan_chay_tab t JOIN nguon n ON n.id = t.nguon_id
                      WHERE t.lan_chay_id = %s ORDER BY n.id, t.tab""", (rid,)))


async def chay_ngay(req):
    log = open(GOC / "chay_tay.log", "ab")
    subprocess.Popen([sys.executable, "-m", "khomy.ingest"], cwd=str(GOC), stdout=log, stderr=log,
                     start_new_session=True)
    return _json({"ok": True, "thong_bao": "Đã bắt đầu đọc dữ liệu, xem tab Nhật ký sau ít phút."})


# ---------- Bước 2: bảng xử lý ----------
TIEU_DE_XL = ["Tracking", "Note", "NgayVeKho", "Tracking đổi", "Kho", "Chuyến", "Ngày đóng chuyến",
              "track đóng chuyến", "repack 1", "repack2", "Thùng", "noname"]
COT_XL = ["tracking", "note", "ngay_ve_kho", "tracking_doi", "kho", "chuyen", "ngay_dong",
          "track_dong", "repack1", "repack2", "thung", "noname"]
LOC_XL = {
    "chua_xep": "chuyen = 'Chưa xếp chuyến'",
    "khong_scan": "note = 'Không scan'",
    "xanh": "mau LIKE '%%xanh%%'",
    "gio_tren": "(mau LIKE '%%gio_tren%%' OR mau LIKE '%%ngay_tren%%')",
    "tach_gop": "note IN ('Tách', 'Gộp')",
    "hana": "mau LIKE '%%hana%%'",
    "giao_jen": "mau LIKE '%%giao_jen%%'",
}


def _dk_xu_ly(req):
    nid = int(req.query_params.get("nguon_id", 0))
    dk, val = ["nguon_id = %s"], [nid]
    loc = req.query_params.get("loc", "")
    if loc in LOC_XL:
        dk.append(LOC_XL[loc])
    kho = req.query_params.get("kho", "")
    if kho:
        dk.append("kho = %s"); val.append(kho)
    chuyen = req.query_params.get("chuyen", "")
    if chuyen:
        dk.append("chuyen = %s"); val.append(chuyen)
    tim = (req.query_params.get("q") or "").strip()
    if tim:
        dk.append("(tracking ILIKE %s OR tracking_doi ILIKE %s OR track_dong ILIKE %s)")
        val += [f"%{tim}%"] * 3
    return " AND ".join(dk), val


async def ds_nguon_xu_ly(req):
    return _json(q("""SELECT n.id, n.ten, t.luc, t.thong_ke FROM nguon n JOIN ket_qua_tong t ON t.nguon_id = n.id
                      ORDER BY n.bat DESC, n.id"""))


async def xu_ly(req):
    w, val = _dk_xu_ly(req)
    nid = val[0]
    p = _trang(req)
    tong = q(f"SELECT count(*) AS n FROM ket_qua WHERE {w}", val, mot=True)["n"]
    rows = q(f"SELECT stt, {', '.join(COT_XL)}, mau, cach_khop FROM ket_qua WHERE {w} ORDER BY stt "
             f"LIMIT {TRANG} OFFSET %s", (*val, (p - 1) * TRANG))
    dem = q("""SELECT count(*) AS tat_ca,
                      count(*) FILTER (WHERE chuyen = 'Chưa xếp chuyến') AS chua_xep,
                      count(*) FILTER (WHERE note = 'Không scan') AS khong_scan,
                      count(*) FILTER (WHERE mau LIKE '%%xanh%%') AS xanh,
                      count(*) FILTER (WHERE mau LIKE '%%gio_tren%%' OR mau LIKE '%%ngay_tren%%') AS gio_tren,
                      count(*) FILTER (WHERE note IN ('Tách', 'Gộp')) AS tach_gop,
                      count(*) FILTER (WHERE mau LIKE '%%hana%%') AS hana,
                      count(*) FILTER (WHERE mau LIKE '%%giao_jen%%') AS giao_jen
               FROM ket_qua WHERE nguon_id = %s""", (nid,), mot=True)
    kho = [r["kho"] for r in q("SELECT DISTINCT kho FROM ket_qua WHERE nguon_id = %s AND kho <> '' ORDER BY 1", (nid,))]
    chuyen = [r["chuyen"] for r in q("""SELECT chuyen FROM ket_qua WHERE nguon_id = %s AND chuyen <> ''
                                       GROUP BY chuyen ORDER BY min(stt)""", (nid,))]
    return _json({"tong": tong, "trang": p, "moi_trang": TRANG, "dong": rows, "dem": dem, "kho": kho, "chuyen": chuyen})


async def tai_xu_ly(req):
    """Tải Excel đúng bộ lọc đang chọn, giữ màu."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    w, val = _dk_xu_ly(req)
    rows = q(f"SELECT {', '.join(COT_XL)}, mau FROM ket_qua WHERE {w} ORDER BY stt", val)
    ten = (q("SELECT ten FROM nguon WHERE id = %s", (val[0],), mot=True) or {"ten": "ket_qua"})["ten"]
    wb = Workbook(); ws = wb.active; ws.title = "Xu ly"
    ws.append(TIEU_DE_XL)
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.freeze_panes = "A2"
    to = {"xanh": PatternFill("solid", fgColor="66FF33"), "chua_xep": PatternFill("solid", fgColor="FFC58A"),
          "khong_scan": PatternFill("solid", fgColor="FFB3B3"), "hana": PatternFill("solid", fgColor="9FD8FF"),
          "giao_jen": PatternFill("solid", fgColor="9EE6DC")}
    to_gio = PatternFill("solid", fgColor="D9B3FF")
    for i, r in enumerate(rows, 2):
        ws.append([r[c] for c in COT_XL])
        mau = r["mau"].split()
        nen = next((to[m] for m in mau if m in to), None)
        if nen:
            for c in ws[i]:
                c.fill = nen
        if "gio_tren" in mau:
            ws.cell(row=i, column=7).fill = to_gio
        if "ngay_tren" in mau:
            ws.cell(row=i, column=3).fill = to_gio
    for col, rong in zip("ABCDEFGHIJKL", (36, 22, 20, 36, 11, 16, 20, 36, 20, 12, 8, 12)):
        ws.column_dimensions[col].width = rong
    buf = io.BytesIO(); wb.save(buf)
    ten_file = "".join(ch if ch.isalnum() else "_" for ch in ten) + f"_{dt.date.today():%Y%m%d}.xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{ten_file}"'})


# ---------- tra tracking (API key) ----------
def _dung_key(req):
    k = req.headers.get("x-api-key", "")
    return bool(k) and any(secrets.compare_digest(k, x) for x in config.API_KEYS)


async def tra(req):
    """GET /api/tra?ma=A,B,C  hoặc  POST /api/tra {"ma": [...]}. Header X-API-Key."""
    if not config.API_KEYS:
        return _loi("Chưa đặt KHOMY_API_KEYS trong .env", 503)
    if not _dung_key(req):
        return _loi("Sai hoặc thiếu X-API-Key", 401)
    if req.method == "POST":
        try:
            ds = (await req.json()).get("ma")
        except Exception:
            return _loi('Cần JSON dạng {"ma": [...]}')
        if not isinstance(ds, list):
            return _loi('Cần JSON dạng {"ma": [...]}')
    else:
        ds = [x for x in re.split(r"[,;\s]+", req.query_params.get("ma", "")) if x]
    if not ds:
        return _loi("Chưa có mã nào")
    if len(ds) > tra_cuu.TOI_DA:
        return _loi(f"Tối đa {tra_cuu.TOI_DA} mã mỗi lần (đang gửi {len(ds)})")
    with _ket_noi() as conn:
        return _json(tra_cuu.tra(conn, ds))


routes = [
    Route("/api/tra", tra, methods=["GET", "POST"]),
    Route("/", trang_chu),
    Route("/api/tong-quan", tong_quan),
    Route("/api/tong-quan/scan", tq_scan),
    Route("/api/tong-quan/chua-dong", tq_chua_dong),
    Route("/api/tong-quan/ve-vn-chua-scan", tq_ve_vn_chua_scan),
    Route("/api/nguon", ds_nguon),
    Route("/api/nguon/them", them_nguon, methods=["POST"]),
    Route("/api/nguon/{id:int}/sua", sua_nguon, methods=["POST"]),
    Route("/api/nguon/{id:int}/doi-link", doi_link, methods=["POST"]),
    Route("/api/kiem-tra-link", kiem_tra_link, methods=["POST"]),
    Route("/api/tab", ds_tab),
    Route("/api/dong", ds_dong),
    Route("/api/tim", tim_ma),
    Route("/api/da-xoa", ds_da_xoa),
    Route("/api/lan-chay", ds_lan_chay),
    Route("/api/lan-chay/{id:int}", chi_tiet_lan_chay),
    Route("/api/chay-ngay", chay_ngay, methods=["POST"]),
    Route("/api/xu-ly/nguon", ds_nguon_xu_ly),
    Route("/api/xu-ly", xu_ly),
    Route("/api/xu-ly/tai", tai_xu_ly),
]

app = Starlette(routes=routes, middleware=[Middleware(DangNhap)])


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("KHOMY_WEB_HOST", "127.0.0.1"), port=int(os.environ.get("KHOMY_WEB_PORT", "8091")), log_level="warning")
