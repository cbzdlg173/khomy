"""Test tích hợp: mã kiểm thử mục D (dữ liệu sáng 30/12/2026) của docs/yeu-cau-7939-tri-va-khop-vn.md.
Cần DB đã chạy khomy.xu_ly (staging). Chạy trên VPS:
  cd /opt/khomy/staging && set -a && . ./.env && set +a && venv/bin/python -m unittest tests.test_ma_30_12 -v
Không có KHOMY_DATABASE_URL -> bỏ qua. Dữ liệu kho đổi về sau thì vài mã có thể đổi trạng thái (đúng là vậy).
"""
import os
import unittest

# (mã, trạng thái cột B tab Tra, chuỗi phải có trong Note / Chuyến)
MA = [
    ("618445", "Đã về VN", "V73"), ("971978", "Đã về VN", "V74"), ("889751", "Đã về VN", "V73"),
    ("906222", "Đã về VN", "V73"), ("318138", None, "1Z300F390300318138"),
    ("E14090", "Đã về VN", ""), ("R60582", "Đã về VN", ""), ("Y85575", "Đã về VN", ""),
    ("S03698", "Đã về VN", ""), ("E43912", "Đã về VN", ""), ("Q86225", "Đã về VN", ""),
    ("1Z1BE584YW51171399", "Đã về VN", "V62"),
    ("4209720678549400150105794105422083", "Đã về VN", "V55"),
    ("42097206785400800260146339105812", "Đã về VN", "V73"),
    ("1001910570160009720600860011609330", "Đã đóng chuyến", "H9"),
    ("1LSCXO507029170", "Chưa xếp chuyến", "nghi trùng: 1NSCX0507029170"),
    ("TBA336809528222", "Chưa xếp chuyến", "nghi trùng: TBA337009528222"),
    ("030972069234690340106807844275", "Chưa xếp chuyến", "Đã giao Trí 28/12 chiều – Trí chưa scan"),
    ("4209720678549205590333348434020708", "Chưa xếp chuyến", "Đã giao Trí 28/12 sáng – Trí chưa scan"),
    # sửa 30/12: Trí scan 9886262 (7 số cuối, duy nhất) -> nối lại; 886262 đã đóng V74 và có trong file VN
    ("C12215229886262", "Đã về VN", "V74"),
]


@unittest.skipUnless(os.environ.get("KHOMY_DATABASE_URL"), "cần DB (KHOMY_DATABASE_URL)")
class TestMa3012(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from khomy import db, tra
        cls.conn = db.ket_noi()
        kq = tra.tra(cls.conn, [m for m, *_ in MA])
        cls.kq = {x["ma"]: x["hien_thi"] for x in kq["ket_qua"]}

    def test_ma(self):
        for ma, tt, co in MA:
            with self.subTest(ma=ma):
                h = self.kq[ma]
                if tt:
                    self.assertEqual(h["trang_thai"], tt, h["note"])
                else:
                    self.assertIn(h["trang_thai"], ("Đã đóng chuyến", "Đã về VN"), h["note"])
                self.assertIn(co, h["note"] + "\n" + h["chuyen"])

    def test_318138_khong_chua_xep(self):
        self.assertNotEqual(self.kq["318138"]["trang_thai"], "Chưa xếp chuyến")

    def test_kiem_thung_1736(self):
        with self.conn.cursor() as cur:
            cur.execute("""SELECT t.thong_ke FROM ket_qua_tong t JOIN nguon n ON n.id = t.nguon_id
                           WHERE n.bat AND n.kieu = 'HANA'""")
            tk = cur.fetchone()[0]
        t = next(t for t in tk["kiem_thung"] if t["dong"] == 1736)
        self.assertEqual((t["ghi"], t["dem"]), (26, 25))
        self.assertIn("9621091390007438759400386545706629", t["nghi_sot"])


if __name__ == "__main__":
    unittest.main()
