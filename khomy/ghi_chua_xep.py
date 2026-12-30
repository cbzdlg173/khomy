"""Ghi tab "Chưa xếp chuyến" của Sheet "Theo dõi chuyến" sau mỗi lần chạy (chốt 05/12/2026).

- Bật khi .env có KHOMY_CHUA_XEP_SHEET (id file) và KHOMY_CHUA_XEP_TAB (prod: file thật, tab "Chưa xếp chuyến";
  staging: file riêng "Theo dõi chuyến (test)"). Ghi bằng bot (service account, quyền Người chỉnh sửa file).
- A Tracking | B Note | C Ngayvekho | D Tracking đổi | E Kho (dòng 1 người dùng tự đặt, không đụng; tab chưa có thì tạo + tiêu đề).
  Dữ liệu = bảng "Tracking chưa đóng chuyến" của Tổng quan (tong_quan.chua_dong: Jen + 7939, bỏ đã về VN,
  bỏ "Tracking đổi của…"). Ngày về kho cũ nhất lên đầu. Mỗi lần: xóa A2:E và G:I rồi ghi lại.
- Note: "tồn N ngày", note của bước 2 (Tách…); Kho "7939 → Jen": "7939 đã giao Jen 30/11 – Jen chưa scan", "tồn N ngày".
- Cột C tô theo số ngày tồn: >30 đỏ nhạt, 8–30 cam nhạt.
- G1 tổng, G2 giờ cập nhật (bảng tóm tắt theo ngày ở G4 bỏ 05/12/2026; G:I vẫn xóa sạch mỗi lần ghi).
- Sửa 30/12/2026: Note bắt đầu bằng trạng thái hàng 7939 ("Còn ở 7939" / "Đã giao Trí 28/12 chiều – Trí chưa scan" /
  "Trí đã scan"…), thêm "nghi trùng: …" (nghi_trung); G3:G5 = số tracking Còn ở 7939 / Trí chưa scan / Trí đã scan.
- Khóa cả tab (chỉ chủ file + bot sửa), mô tả KHOA.
Lỗi Sheets API không làm hỏng lần đọc dữ liệu: chay_an_toan trả dòng ghi chú cho nhật ký.
"""
import datetime as dt
import json
import logging

from google.oauth2 import service_account
from googleapiclient.discovery import build

from . import config, nghi_trung, tong_quan
from .sheets import _a1, _goi
from .xu_ly_7939 import CON_O_7939, GIAO_JEN, KHO_GIAO_JEN, TRI_CHUA_SCAN
from .xu_ly_jen import TRI_DA_SCAN, chuan

log = logging.getLogger("khomy.ghi_chua_xep")
VN = dt.timezone(dt.timedelta(hours=7))
TIEU_DE = ["Tracking", "Note", "Ngayvekho", "Tracking đổi", "Kho"]
KHOA = "khomy: tab chưa xếp chuyến (chỉ chủ file + bot sửa)"
DO, CAM = {"red": 0.957, "green": 0.8, "blue": 0.8}, {"red": 0.988, "green": 0.898, "blue": 0.804}   # #f4cccc, #fce5cd


def _bot():
    creds = service_account.Credentials.from_service_account_file(
        config.GOOGLE_CREDENTIALS, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    with open(config.GOOGLE_CREDENTIALS) as f:
        email = json.load(f)["client_email"]
    return build("sheets", "v4", credentials=creds, cache_discovery=False).spreadsheets(), email



def du_lieu(conn, hom_nay=None):
    """Các dòng (đã sắp) cho tab: dict a..e + ton (số ngày tồn) + ngay (date về kho) + jen (bool)."""
    rows = tong_quan.chua_dong(conn, hom_nay)[0]
    nt = nghi_trung.chi_muc(conn)
    xa = dt.date(9999, 1, 1)
    rows.sort(key=lambda r: ((r["ve_kho_ngay"] or r["_tu"]) is None, r["ve_kho_ngay"] or r["_tu"] or xa))
    ra = []
    for r in rows:
        ton = [f"tồn {r['so_ngay_ton']} ngày"] if r["so_ngay_ton"] is not None else []
        if r["kho"] == KHO_GIAO_JEN:            # đã giao Trí, Trí chưa scan: giao + tồn (chốt 05/12, 30/12/2026)
            note = [r["note"] or f"{GIAO_JEN} – {TRI_CHUA_SCAN}"] + ton
            loai = "tri_chua_scan"
        elif r["note"].startswith((CON_O_7939, TRI_DA_SCAN)):
            note = [r["note"]] + ton
            loai = "con_o_7939" if r["note"].startswith(CON_O_7939) else "tri_da_scan"
        else:
            note = ton + ([r["note"]] if r["note"] else [])
            loai = ""
        nghi = nghi_trung.note(nt.tim(r["tracking"] or r["track_dong"], r["tracking_doi"]))
        if nghi:
            note.append(nghi)
        ra.append({"o": [r["tracking"] or r["track_dong"], ", ".join(note), r["ngay_ve_kho"], r["tracking_doi"], r["kho"]],
                   "ton": r["so_ngay_ton"], "ngay": r["ve_kho_ngay"], "jen": r["kieu"] == "JEN", "loai": loai})
    return ra


def dem_7939(ra):
    """Số tracking (khác nhau) theo trạng thái hàng 7939 chưa đóng chuyến."""
    ma = {"con_o_7939": set(), "tri_chua_scan": set(), "tri_da_scan": set()}
    for r in ra:
        if r["loai"]:
            ma[r["loai"]].add(chuan(r["o"][0]))
    return {k: len(v) for k, v in ma.items()}


def ghi(conn, sid, tab, bay=None):
    bay = bay or dt.datetime.now(VN)
    ra = du_lieu(conn, bay.date())
    svc, bot = _bot()
    meta = _goi(svc.get(spreadsheetId=sid, fields="sheets(properties(sheetId,title,gridProperties),protectedRanges)"))
    sh = next((s for s in meta["sheets"] if s["properties"]["title"] == tab), None)
    if sh is None:                                   # tab thử (staging) chưa có: tạo + tiêu đề
        r = _goi(svc.batchUpdate(spreadsheetId=sid, body={"requests": [{"addSheet": {"properties": {"title": tab}}}]}))
        sh = {"properties": r["replies"][0]["addSheet"]["properties"], "protectedRanges": []}
        _goi(svc.values().update(spreadsheetId=sid, range=_a1(tab, "A1:E1"), valueInputOption="RAW",
                                 body={"values": [TIEU_DE]}))
    sid_tab = sh["properties"]["sheetId"]
    luoi = sh["properties"].get("gridProperties", {})
    can_dong = len(ra) + 1
    yc = []
    if luoi.get("rowCount", 1000) < can_dong:
        yc.append({"appendDimension": {"sheetId": sid_tab, "dimension": "ROWS", "length": can_dong - luoi["rowCount"]}})
    if luoi.get("columnCount", 26) < 9:
        yc.append({"appendDimension": {"sheetId": sid_tab, "dimension": "COLUMNS", "length": 9 - luoi["columnCount"]}})
    if yc:
        _goi(svc.batchUpdate(spreadsheetId=sid, body={"requests": yc}))
    so_dong = max(luoi.get("rowCount", 1000), can_dong)

    _goi(svc.values().batchClear(spreadsheetId=sid, body={"ranges": [_a1(tab, "A2:E"), _a1(tab, "G1:I")]}))
    gia_tri = [{"range": _a1(tab, f"A2:E{len(ra) + 1}"), "values": [r["o"] for r in ra]}] if ra else []
    dem = dem_7939(ra)
    gia_tri += [{"range": _a1(tab, "G1:G5"), "values": [[f"Tổng tồn: {len(ra)} tracking"],
                                                        [f"Cập nhật lúc: {bay:%d/%m/%Y %H:%M}"],
                                                        [f"Còn ở 7939: {dem['con_o_7939']}"],
                                                        [f"Trí chưa scan: {dem['tri_chua_scan']}"],
                                                        [f"Trí đã scan: {dem['tri_da_scan']}"]]}]
    _goi(svc.values().batchUpdate(spreadsheetId=sid, body={"valueInputOption": "RAW", "data": gia_tri}))

    vung = lambda r0, r1, c0, c1: {"sheetId": sid_tab, "startRowIndex": r0, "endRowIndex": r1,
                                   "startColumnIndex": c0, "endColumnIndex": c1}
    dam = lambda v, b: {"repeatCell": {"range": v, "cell": {"userEnteredFormat": {"textFormat": {"bold": b}}},
                                       "fields": "userEnteredFormat.textFormat.bold"}}
    yc = [{"repeatCell": {"range": vung(1, so_dong, 2, 3), "cell": {"userEnteredFormat": {}},
                          "fields": "userEnteredFormat.backgroundColor"}},
          dam(vung(0, so_dong, 6, 9), False), dam(vung(0, 1, 6, 7), True)]
    if ra:
        yc.append({"updateCells": {"range": vung(1, len(ra) + 1, 2, 3), "fields": "userEnteredFormat.backgroundColor",
                                   "rows": [{"values": [{"userEnteredFormat": (
                                       {"backgroundColor": DO} if (r["ton"] or 0) > 30 else
                                       {"backgroundColor": CAM} if (r["ton"] or 0) >= 8 else {})}]} for r in ra]}})
    if not any(p.get("description") == KHOA for p in sh.get("protectedRanges", [])):
        yc.append({"addProtectedRange": {"protectedRange": {
            "range": {"sheetId": sid_tab}, "description": KHOA, "warningOnly": False, "editors": {"users": [bot]}}}})
    _goi(svc.batchUpdate(spreadsheetId=sid, body={"requests": yc}))
    return f"Ghi tab {tab}: {len(ra)} tracking, " + ", ".join(f"{k} {v}" for k, v in dem.items())


def chay_an_toan(conn):
    """Gọi sau mỗi lần chạy. Không bật -> None. Lỗi -> chuỗi lỗi (không ném ra ngoài)."""
    sid, tab = config.CHUA_XEP_SHEET, config.CHUA_XEP_TAB
    if not (sid and tab):
        return None
    try:
        kq = ghi(conn, sid, tab)
        log.info(kq)
        return kq
    except Exception as e:  # lỗi Sheets API không làm hỏng lần đọc dữ liệu
        conn.rollback()
        log.exception("Lỗi ghi tab %s", tab)
        return f"Ghi tab {tab}: lỗi {e}"[:500]


if __name__ == "__main__":       # chạy tay: python -m khomy.ghi_chua_xep
    import sys
    from . import db
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(chay_an_toan(db.ket_noi()))
    sys.exit(0)
