"""Tiện ích cho nguồn: lấy ID file từ link Google Sheet."""
import re

KIEU_HOP_LE = ("JEN", "HANA", "NONAME", "VN")
TAI_KHOAN_HOP_LE = ("bot", "user")


def id_tu_link(link):
    """Nhận link dạng https://docs.google.com/spreadsheets/d/<ID>/edit... hoặc chính ID."""
    s = (link or "").strip()
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]{20,})", s)
    if m:
        return m.group(1)
    if re.fullmatch(r"[a-zA-Z0-9_-]{20,}", s):
        return s
    return None


def link_chuan(sid):
    return f"https://docs.google.com/spreadsheets/d/{sid}/edit"
