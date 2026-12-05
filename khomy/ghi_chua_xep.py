"""Ghi tab "Chưa xếp chuyến" của Sheet "Theo dõi chuyến" sau mỗi lần chạy (chốt 05/12/2026).

- Bật khi .env có KHOMY_CHUA_XEP_SHEET (id file) và KHOMY_CHUA_XEP_TAB (prod: file thật, tab "Chưa xếp chuyến";
  staging: file riêng "Theo dõi chuyến (test)"). Ghi bằng bot (service account, quyền Người chỉnh sửa file).
- A Tracking | B Note | C Ngayvekho | D Tracking đổi | E Kho (dòng 1 người dùng tự đặt, không đụng; tab chưa có thì tạo + tiêu đề).
  Dữ liệu = bảng "Tracking chưa đóng chuyến" của Tổng quan (tong_quan.chua_dong: Jen + 7939, bỏ đã về VN,
  bỏ "Tracking đổi của…"). Ngày về kho cũ nhất lên đầu. Mỗi lần: xóa A2:E và G:I rồi ghi lại.
- Note: "tồn N ngày", note của bước 2 (Tách…), "Jen chưa scan, giao 30/11" (Kho "7939 → Jen").
- Cột C tô theo số ngày tồn: >30 đỏ nhạt, 8–30 cam nhạt.
- G1 tổng, G2 giờ cập nhật, G4:I bảng Ngày về kho | Số tracking | Jen / 7939, dòng Tổng cuối.
- Khóa cả tab (chỉ chủ file + bot sửa), mô tả KHOA.
Lỗi Sheets API không làm hỏng lần đọc dữ liệu: chay_an_toan trả dòng ghi chú cho nhật ký.
"""
import datetime as dt
import json
import logging
from collections import Counter, OrderedDict

from google.oauth2 import service_account
from googleapiclient.discovery import build

from . import config, tong_quan
from .sheets import _a1, _goi
from .xu_ly_7939 import KHO_GIAO_JEN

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


def _ngay_ngan(s):
    return s.split(" ")[0][:5] if s else ""          # "30/11/2026 10:00" -> "30/11"


def du_lieu(conn, hom_nay=None):
    """Các dòng (đã sắp) cho tab: dict a..e + ton (số ngày tồn) + ngay (date về kho) + jen (bool)."""
    rows = tong_quan.chua_dong(conn, hom_nay)[0]
    xa = dt.date(9999, 1, 1)
    rows.sort(key=lambda r: ((r["ve_kho_ngay"] or r["_tu"]) is None, r["ve_kho_ngay"] or r["_tu"] or xa))
    ra = []
    for r in rows:
        note = []
        if r["so_ngay_ton"] is not None:
            note.append(f"tồn {r['so_ngay_ton']} ngày")
        if r["note"]:
            note.append(r["note"])
        if r["kho"] == KHO_GIAO_JEN and "Jen chưa scan" not in r["note"]:     # bước 2 thường đã ghi sẵn
            note.append("Jen chưa scan" + (f", giao {_ngay_ngan(r['giao'])}" if r["giao"] else ""))
        ra.append({"o": [r["tracking"] or r["track_dong"], ", ".join(note), r["ngay_ve_kho"], r["tracking_doi"], r["kho"]],
                   "ton": r["so_ngay_ton"], "ngay": r["ve_kho_ngay"], "jen": r["kieu"] == "JEN"})
    return ra


def tom_tat(ra):
    """[(ngày 'dd/mm/yyyy' hoặc 'Không có ngày', số, 'jen / 7939')] theo ngày về kho, cũ nhất trên cùng."""
    theo = OrderedDict()
    for r in sorted(ra, key=lambda r: (r["ngay"] is None, r["ngay"] or dt.date.max)):
        k = f"{r['ngay']:%d/%m/%Y}" if r["ngay"] else "Không có ngày"
        theo.setdefault(k, Counter())["jen" if r["jen"] else "7939"] += 1
    return [(k, c["jen"] + c["7939"], f"{c['jen']} / {c['7939']}") for k, c in theo.items()]


def ghi(conn, sid, tab, bay=None):
    bay = bay or dt.datetime.now(VN)
    ra = du_lieu(conn, bay.date())
    tt = tom_tat(ra)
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
    can_dong = max(len(ra) + 1, len(tt) + 6)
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
    gia_tri += [{"range": _a1(tab, "G1:G2"), "values": [[f"Tổng tồn: {len(ra)} tracking"],
                                                        [f"Cập nhật lúc: {bay:%d/%m/%Y %H:%M}"]]},
                {"range": _a1(tab, f"G4:I{len(tt) + 5}"),
                 "values": [["Ngày về kho", "Số tracking", "Jen / 7939"]] + [list(x) for x in tt] +
                           [["Tổng", len(ra), f"{sum(1 for r in ra if r['jen'])} / {sum(1 for r in ra if not r['jen'])}"]]}]
    _goi(svc.values().batchUpdate(spreadsheetId=sid, body={"valueInputOption": "RAW", "data": gia_tri}))

    vung = lambda r0, r1, c0, c1: {"sheetId": sid_tab, "startRowIndex": r0, "endRowIndex": r1,
                                   "startColumnIndex": c0, "endColumnIndex": c1}
    dam = lambda v, b: {"repeatCell": {"range": v, "cell": {"userEnteredFormat": {"textFormat": {"bold": b}}},
                                       "fields": "userEnteredFormat.textFormat.bold"}}
    yc = [{"repeatCell": {"range": vung(1, so_dong, 2, 3), "cell": {"userEnteredFormat": {}},
                          "fields": "userEnteredFormat.backgroundColor"}},
          dam(vung(0, so_dong, 6, 9), False), dam(vung(0, 1, 6, 7), True), dam(vung(3, 4, 6, 9), True),
          dam(vung(len(tt) + 4, len(tt) + 5, 6, 9), True)]
    if ra:
        yc.append({"updateCells": {"range": vung(1, len(ra) + 1, 2, 3), "fields": "userEnteredFormat.backgroundColor",
                                   "rows": [{"values": [{"userEnteredFormat": (
                                       {"backgroundColor": DO} if (r["ton"] or 0) > 30 else
                                       {"backgroundColor": CAM} if (r["ton"] or 0) >= 8 else {})}]} for r in ra]}})
    if not any(p.get("description") == KHOA for p in sh.get("protectedRanges", [])):
        yc.append({"addProtectedRange": {"protectedRange": {
            "range": {"sheetId": sid_tab}, "description": KHOA, "warningOnly": False, "editors": {"users": [bot]}}}})
    _goi(svc.batchUpdate(spreadsheetId=sid, body={"requests": yc}))
    return f"Ghi tab {tab}: {len(ra)} tracking"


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
