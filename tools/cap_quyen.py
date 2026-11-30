"""Cấp quyền cho VPS đọc Google Sheet bằng tài khoản cá nhân (vd fastmuaho@gmail.com). Chạy MỘT LẦN trên máy Windows.

Cần: file client_secret.json (OAuth client loại Desktop app) đặt cùng thư mục với file này.
Cài:  pip install google-auth-oauthlib
Chạy: python cap_quyen.py
-> Trình duyệt mở ra, ĐĂNG NHẬP ĐÚNG fastmuaho@gmail.com, bấm Cho phép.
-> Tạo file fastmuaho_token.json: chép lên VPS vào /opt/khomy/secrets/ (chmod 600). KHÔNG đẩy lên GitHub.
Quyền xin cấp: CHỈ ĐỌC Google Sheet (spreadsheets.readonly).
"""
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
with open("fastmuaho_token.json", "w", encoding="utf-8") as f:
    f.write(creds.to_json())
print("Xong: đã tạo fastmuaho_token.json (có refresh_token:", bool(creds.refresh_token), ")")
