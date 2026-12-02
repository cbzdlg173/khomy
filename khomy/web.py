"""Giao diện web xem dữ liệu và quản lý nguồn.

Chạy:  venv/bin/python -m khomy.web     (cổng lấy từ KHOMY_WEB_PORT, mặc định 8091)
Mở:    từ máy mình, tạo SSH tunnel rồi vào http://localhost:8091
"""
import base64
import datetime as dt
import os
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

from . import config, nguon as ng

STATIC = Path(__file__).parent / "static"
GOC = Path(__file__).resolve().parent.parent
WEB_USER = os.environ.get("KHOMY_WEB_USER", "admin")
WEB_PASSWORD = os.environ.get("KHOMY_WEB_PASSWORD", "")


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
    nguon = q("""
        SELECT n.id, n.ten, n.kieu, n.tai_khoan, n.bat, n.link, n.luu_tru_luc,
               count(t.tab) AS so_tab, coalesce(sum(t.so_dong), 0) AS so_dong,
               max(t.cap_nhat_luc) AS noi_dung_doi_luc, max(t.kiem_tra_luc) AS doc_luc,
               (SELECT count(*) FROM dong_da_xoa x WHERE x.nguon_id = n.id AND x.xoa_luc > now() - interval '7 days') AS xoa_7_ngay
        FROM nguon n LEFT JOIN raw_tab t ON t.nguon_id = n.id
        GROUP BY n.id ORDER BY n.bat DESC, n.id""")
    lan = q("""SELECT id, bat_dau, ket_thuc, trang_thai, ghi_chu FROM lan_chay ORDER BY id DESC LIMIT 1""", mot=True)
    loi = q("""SELECT n.ten, t.ket_qua FROM lan_chay_tab t JOIN nguon n ON n.id = t.nguon_id
               WHERE t.lan_chay_id = (SELECT max(id) FROM lan_chay) AND t.ket_qua LIKE 'lỗi%%'""")
    return _json({"nguon": nguon, "lan_chay": lan, "loi": loi})


async def ds_nguon(req):
    return _json(q("""SELECT id, ten, kieu, tai_khoan, bat, link, spreadsheet_id, tu_ngay, ghi_chu,
                             them_luc, luu_tru_luc, thay_bang FROM nguon ORDER BY bat DESC, id"""))


async def kiem_tra_link(req):
    d = await req.json()
    sid = ng.id_tu_link(d.get("link"))
    if not sid:
        return _loi("Link không đúng dạng Google Sheet")
    tk = d.get("tai_khoan") or "bot"
    try:
        from .sheets import Sheets
        tieu_de, tabs = Sheets(tk).danh_sach_tab(sid)
    except Exception as e:
        s = str(e)
        if "403" in s or "permission" in s.lower():
            return _loi("Tài khoản đang chọn chưa có quyền xem file này. Chia sẻ file cho tài khoản đó, "
                        "hoặc đổi sang tài khoản fastmuaho nếu fastmuaho xem được.")
        if "404" in s:
            return _loi("Không tìm thấy file (link sai hoặc file đã bị xóa).")
        return _loi("Lỗi khi đọc file: " + s[:300])
    da_co = q("SELECT ten FROM nguon WHERE spreadsheet_id = %s", (sid,), mot=True)
    return _json({"spreadsheet_id": sid, "tieu_de": tieu_de, "tabs": tabs, "da_co": da_co and da_co["ten"]})


def _kiem_tra_du_lieu_nguon(d):
    sid = ng.id_tu_link(d.get("link"))
    if not sid:
        return None, "Link không đúng dạng Google Sheet"
    if (d.get("kieu") or "").upper() not in ng.KIEU_HOP_LE:
        return None, "Kiểu nguồn phải là một trong: " + ", ".join(ng.KIEU_HOP_LE)
    if (d.get("tai_khoan") or "bot") not in ng.TAI_KHOAN_HOP_LE:
        return None, "Tài khoản đọc không hợp lệ"
    if not (d.get("ten") or "").strip():
        return None, "Chưa đặt tên nguồn"
    return sid, None


def _dang_doc(sid):
    r = q("SELECT ten FROM nguon WHERE spreadsheet_id = %s AND bat", (sid,), mot=True)
    return r and r["ten"]


async def them_nguon(req):
    d = await req.json()
    sid, loi = _kiem_tra_du_lieu_nguon(d)
    if loi:
        return _loi(loi)
    if q("SELECT 1 AS x FROM nguon WHERE ten = %s", (d["ten"].strip(),), mot=True):
        return _loi("Tên nguồn đã có, đặt tên khác")
    if _dang_doc(sid):
        return _loi(f"File này đang được đọc ở nguồn “{_dang_doc(sid)}”")
    r = q("""INSERT INTO nguon (ten, kieu, spreadsheet_id, link, tai_khoan, tu_ngay, ghi_chu)
             VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
          (d["ten"].strip(), d["kieu"].upper(), sid, ng.link_chuan(sid), d.get("tai_khoan") or "bot",
           d.get("tu_ngay") or None, d.get("ghi_chu") or None), mot=True)
    return _json(r)


async def sua_nguon(req):
    nid = int(req.path_params["id"])
    d = await req.json()
    cot, val = [], []
    if "bat" in d:
        cot.append("bat = %s"); val.append(bool(d["bat"]))
    if "tai_khoan" in d:
        if d["tai_khoan"] not in ng.TAI_KHOAN_HOP_LE:
            return _loi("Tài khoản đọc không hợp lệ")
        cot.append("tai_khoan = %s"); val.append(d["tai_khoan"])
    if "tu_ngay" in d:
        cot.append("tu_ngay = %s"); val.append(d["tu_ngay"] or None)
    if "ten" in d and d["ten"].strip():
        cot.append("ten = %s"); val.append(d["ten"].strip())
    if "ghi_chu" in d:
        cot.append("ghi_chu = %s"); val.append(d["ghi_chu"] or None)
    if not cot:
        return _loi("Không có gì để sửa")
    q("UPDATE nguon SET " + ", ".join(cot) + " WHERE id = %s", (*val, nid))
    return _json({"ok": True})


async def thay_file(req):
    """Kho đổi sang file mới: tạo nguồn mới (cùng kiểu, cùng tài khoản), nguồn cũ ngừng đọc nhưng GIỮ dữ liệu."""
    nid = int(req.path_params["id"])
    d = await req.json()
    cu = q("SELECT * FROM nguon WHERE id = %s", (nid,), mot=True)
    if not cu:
        return _loi("Không có nguồn này", 404)
    sid = ng.id_tu_link(d.get("link"))
    if not sid:
        return _loi("Link không đúng dạng Google Sheet")
    if not cu["bat"] and cu["thay_bang"]:
        return _loi("Nguồn này đã được thay bằng file khác rồi")
    if sid == cu["spreadsheet_id"]:
        return _loi("Link mới trùng với file đang dùng")
    if _dang_doc(sid):
        return _loi(f"File này đang được đọc ở nguồn “{_dang_doc(sid)}”")
    ten_moi = (d.get("ten") or "").strip() or f"{cu['ten']} ({dt.date.today():%m/%Y})"
    if q("SELECT 1 AS x FROM nguon WHERE ten = %s", (ten_moi,), mot=True):
        return _loi("Tên nguồn mới đã có, đặt tên khác")
    moi = q("""INSERT INTO nguon (ten, kieu, spreadsheet_id, link, tai_khoan, tu_ngay, ghi_chu)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (ten_moi, cu["kieu"], sid, ng.link_chuan(sid), cu["tai_khoan"], cu["tu_ngay"],
             f"Thay cho: {cu['ten']}"), mot=True)
    q("UPDATE nguon SET bat = false, luu_tru_luc = now(), thay_bang = %s WHERE id = %s", (moi["id"], nid))
    return _json({"id": moi["id"], "ten": ten_moi})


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


routes = [
    Route("/", trang_chu),
    Route("/api/tong-quan", tong_quan),
    Route("/api/nguon", ds_nguon),
    Route("/api/nguon/them", them_nguon, methods=["POST"]),
    Route("/api/nguon/{id:int}/sua", sua_nguon, methods=["POST"]),
    Route("/api/nguon/{id:int}/thay-file", thay_file, methods=["POST"]),
    Route("/api/kiem-tra-link", kiem_tra_link, methods=["POST"]),
    Route("/api/tab", ds_tab),
    Route("/api/dong", ds_dong),
    Route("/api/tim", tim_ma),
    Route("/api/da-xoa", ds_da_xoa),
    Route("/api/lan-chay", ds_lan_chay),
    Route("/api/lan-chay/{id:int}", chi_tiet_lan_chay),
    Route("/api/chay-ngay", chay_ngay, methods=["POST"]),
]

app = Starlette(routes=routes, middleware=[Middleware(DangNhap)])


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("KHOMY_WEB_PORT", "8091")), log_level="warning")
