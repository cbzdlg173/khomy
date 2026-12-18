"""Đọc cấu hình từ biến môi trường (file .env)."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # không có python-dotenv thì đọc thẳng biến môi trường
    pass

DATABASE_URL = os.environ.get("KHOMY_DATABASE_URL", "postgresql://khomy@localhost:5432/khomy")
GOOGLE_CREDENTIALS = os.environ.get("KHOMY_GOOGLE_CREDENTIALS", "/opt/khomy/secrets/google.json")
# Mã đăng nhập tài khoản Google cá nhân (vd fastmuaho) - tạo bằng tools/cap_quyen.py
GOOGLE_USER_TOKEN = os.environ.get("KHOMY_GOOGLE_USER_TOKEN", "/opt/khomy/secrets/fastmuaho_token.json")
# Số tab đọc trong một lần gọi API (giữ nhỏ để không vượt giới hạn dung lượng trả về)
TABS_PER_REQUEST = int(os.environ.get("KHOMY_TABS_PER_REQUEST", "8"))
# Khóa cho API /api/tra (Apps Script gọi vào), nhiều khóa cách nhau bằng dấu phẩy. Gửi qua header X-API-Key.
API_KEYS = [k.strip() for k in os.environ.get("KHOMY_API_KEYS", "").split(",") if k.strip()]
# Tab "Chưa xếp chuyến" của Sheet "Theo dõi chuyến" (khomy.ghi_chua_xep): để trống = không ghi.
# prod: file thật, tab "Chưa xếp chuyến"; staging: file riêng "Theo dõi chuyến (test)" (không ghi file thật).
CHUA_XEP_SHEET = os.environ.get("KHOMY_CHUA_XEP_SHEET", "")
CHUA_XEP_TAB = os.environ.get("KHOMY_CHUA_XEP_TAB", "")
# Tự up web tracking (khomy.up_web). Để trống KHOMY_UPWEB_URL = không chạy.
# staging: KHOMY_UPWEB_DRY_RUN=1 (tạo file + ghi tab Up web của Sheet test, không up). prod: 0 = up thật.
UPWEB_URL = os.environ.get("KHOMY_UPWEB_URL", "").rstrip("/")
UPWEB_DRY_RUN = os.environ.get("KHOMY_UPWEB_DRY_RUN", "1") != "0"
UPWEB_TAI_KHOAN = os.environ.get("KHOMY_UPWEB_TAI_KHOAN", "/opt/khomy/secrets/upweb.json")   # {"user","pass"}
UPWEB_THU_MUC = os.environ.get("KHOMY_UPWEB_THU_MUC", str(Path(__file__).resolve().parent.parent / "upweb"))
UPWEB_TAB = os.environ.get("KHOMY_UPWEB_TAB", "Up web")          # tab trong file KHOMY_CHUA_XEP_SHEET
UPWEB_NONAME = os.environ.get("KHOMY_UPWEB_NONAME", "0") == "1"  # NONAME chưa xét: mặc định tắt
