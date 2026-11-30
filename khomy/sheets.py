"""Đọc Google Sheet bằng tài khoản dịch vụ (Sheets API v4)."""
import random
import time

from google.oauth2 import service_account
from google.oauth2.credentials import Credentials as UserCredentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from . import config

SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]


def _client(tai_khoan="bot"):
    """tai_khoan = 'bot'  -> tài khoản dịch vụ (file phải chia sẻ cho email bot)
       tai_khoan = 'user' -> tài khoản Google cá nhân đã cấp quyền (đọc được mọi file tài khoản đó xem được)"""
    if tai_khoan == "user":
        creds = UserCredentials.from_authorized_user_file(config.GOOGLE_USER_TOKEN, SCOPES)
        if not creds.valid:
            creds.refresh(Request())   # mã truy cập hết hạn sau 1 giờ: tự làm mới bằng refresh token
    else:
        creds = service_account.Credentials.from_service_account_file(config.GOOGLE_CREDENTIALS, scopes=SCOPES)
    return build("sheets", "v4", credentials=creds, cache_discovery=False)


def _goi(req, lan=6):
    """Gọi API, tự thử lại khi bị giới hạn tần suất (429) hoặc lỗi máy chủ (5xx)."""
    for i in range(lan):
        try:
            return req.execute()
        except HttpError as e:
            code = getattr(e.resp, "status", 0)
            if code in (429, 500, 502, 503, 504) and i < lan - 1:
                time.sleep(min(60, 2 ** i + random.random()))
                continue
            raise


def _a1(tab, cot=None):
    """Chỉ ghi tên tab = lấy toàn bộ vùng có dữ liệu (tránh lỗi vượt số cột của tab)."""
    q = "'" + tab.replace("'", "''") + "'"
    return q + "!" + cot if cot else q


class Sheets:
    def __init__(self, tai_khoan="bot"):
        self.svc = _client(tai_khoan).spreadsheets()

    def danh_sach_tab(self, sid):
        meta = _goi(self.svc.get(spreadsheetId=sid, fields="properties.title,sheets.properties(title,gridProperties)"))
        return meta["properties"]["title"], [s["properties"]["title"] for s in meta.get("sheets", [])]

    def doc_tabs(self, sid, tabs, per_request):
        """Đọc toàn bộ ô (chữ hiển thị) của các tab. Trả về {tab: values}."""
        out = {}
        for i in range(0, len(tabs), per_request):
            nhom = tabs[i:i + per_request]
            res = _goi(self.svc.values().batchGet(
                spreadsheetId=sid, ranges=[_a1(t) for t in nhom],
                valueRenderOption="FORMATTED_VALUE", majorDimension="ROWS"))
            for t, vr in zip(nhom, res.get("valueRanges", [])):
                out[t] = vr.get("values", [])
        return out

    def doc_cot_a_goc(self, sid, tab):
        """Giá trị gốc cột A (ngày dạng số serial) - dùng cho file Hàng về VN."""
        res = _goi(self.svc.values().get(
            spreadsheetId=sid, range=_a1(tab, "A:A"), valueRenderOption="UNFORMATTED_VALUE",
            dateTimeRenderOption="SERIAL_NUMBER", majorDimension="ROWS"))
        return [(r[0] if r else None) for r in res.get("values", [])]
