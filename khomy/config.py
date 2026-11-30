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
# Số tab đọc trong một lần gọi API (giữ nhỏ để không vượt giới hạn dung lượng trả về)
TABS_PER_REQUEST = int(os.environ.get("KHOMY_TABS_PER_REQUEST", "8"))
