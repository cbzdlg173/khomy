"""Unit test quy luật 30/12/2026 (docs/yeu-cau-7939-tri-va-khop-vn.md), không cần DB.
Chạy:  python -m unittest discover -s tests -v
"""
import datetime as dt
import unittest

from khomy import nghi_trung, ve_vn, vet_duoi, xu_ly_7939 as x7, xu_ly_jen as xj


class TestChuanWm(unittest.TestCase):
    def test_bo_ky_tu_la_cuoi(self):
        self.assertEqual(xj.chuan("s03698E3501`"), "S03698E3501")
        self.assertEqual(xj.chuan("79477-1"), "79477-1")

    def test_wm(self):
        self.assertEqual(xj.wm_goc("X12345"), "X12345")
        self.assertEqual(xj.wm_goc("x12345e678"), "X12345")
        self.assertEqual(xj.wm_goc("e14090\\E0263"), "E14090")       # ký tự lạ giữa
        self.assertEqual(xj.wm_goc("s03698E3501`"), "S03698")         # ký tự lạ cuối
        self.assertEqual(xj.wm_goc("E1090E43912"), "E43912")          # dạng đảo
        self.assertEqual(xj.wm_goc("1Z1Y403EYW10618445"), "")

    def test_bo_khop_wm(self):
        h = xj._Hang(0, "16027", 1, "21/09/2026 08:28:00", "E14090", "")
        khop = xj._tao_bo_khop([h])
        self.assertEqual([c for _, c in khop("e14090\\E0263")], ["wm"])


class TestNoiMa6So(unittest.TestCase):
    def test_uu_tien_cung_phu(self):
        h = xj._Hang(0, "7939", 1, "14/12/2026 12:00:31", "618445", "4209720692612999951512571324015866")
        g1 = xj._Hang(1, "7939", 0, "11/12/2026 19:49:54", "1Z1Y403EYW10618445", "4209720692612999951512571324015866")
        g2 = xj._Hang(2, "7939", 0, "11/12/2026 19:49:54", "1Z999999YW99618445", "")
        self.assertEqual(xj.noi_ma_ngan([h], [g1, g2]), 1)
        self.assertEqual(h.tracking, "1Z1Y403EYW10618445")
        self.assertEqual(h.ma_ngan, "618445")
        self.assertIn("618445", h.khoa)

    def test_ma_7_so(self):
        # Trí scan 9886262 = 7 số cuối của C12215229886262 (duy nhất) -> nối lại
        h = xj._Hang(0, "7939", 1, "17/12/2026 13:16:05", "9886262", "")
        g = xj._Hang(1, "7939", 0, "15/12/2026 20:19:39", "C12215229886262", "")
        khac = xj._Hang(2, "7939", 0, "15/12/2026 20:19:39", "C12215220000262", "")
        self.assertEqual(xj.noi_ma_ngan([h], [g, khac]), 1)
        self.assertEqual((h.tracking, h.ma_ngan), ("C12215229886262", "9886262"))
        # sau khi nối, tab chuyến ghi 6 số "886262" vẫn khớp dòng này
        self.assertEqual([c for _, c in xj._tao_bo_khop([h])("886262")], ["duoi"])

    def test_khong_duy_nhat_khong_noi(self):
        h = xj._Hang(0, "7939", 1, "21/12/2026 11:21:40", "318138", "")
        g1 = xj._Hang(1, "7939", 0, "19/12/2026", "1Z300F390300318138", "")
        g2 = xj._Hang(2, "7939", 0, "19/12/2026", "1Z300F390399318138", "")
        self.assertEqual(xj.noi_ma_ngan([h], [g1, g2]), 0)
        self.assertEqual(xj.noi_ma_ngan([h], [g1]), 1)


class TestGiaoTri(unittest.TestCase):
    def setUp(self):
        r = lambda gio, ma, d="", f="": [gio, ma, "", d, "", f]
        self.rows = [["Ngày giờ Scan", "Trackings", "Trackings phụ", "Ghi Chu"],
                     r("01/12/2026 10:00:00", "CU0000000001"),
                     r("01/12/2026 10:01:00", "CU0000000002"),
                     r("01/12/2026 10:02:00", "MOI000000003", "", "2 track drop ngay 09/12/26 AM"),
                     r("02/12/2026 10:00:00", "MOI000000004"),
                     r("02/12/2026 10:01:00", "MOI000000005", "3"),           # thùng ghi 3, đếm 5 dòng
                     r("02/12/2026 10:02:00", "MOI000000006", "", "2 track drop ngay 28/12/26 PM"),
                     r("03/12/2026 10:00:00", "SAU000000007")]

    def test_ngay_giao(self):
        ng, moc, thung = x7.doc_giao_tri(self.rows)
        self.assertEqual(ng["CU0000000001"], (x7.KHONG_RO_GIAO, None))      # mốc đầu chỉ áp dụng N dòng cuối
        self.assertEqual(ng["CU0000000002"][0], "09/12 sáng")
        self.assertEqual(ng["MOI000000003"], ("09/12 sáng", dt.date(2026, 12, 9)))
        self.assertEqual(ng["MOI000000004"][0], "28/12 chiều")
        self.assertEqual(ng["SAU000000007"], (x7.CHUA_GHI_CHO, None))
        self.assertEqual([m["nhan"] for m in moc], ["09/12 sáng", "28/12 chiều"])

    def test_kiem_thung(self):
        _, _, thung = x7.doc_giao_tri(self.rows)
        self.assertEqual([(t["ghi"], t["dem"]) for t in thung], [(3, 5)])
        luot = [("SCAN DAILY 6", "01/12/2026 10:01:30", "SOT000000009", "", False),
                ("SCAN DAILY 6", "01/12/2026 10:01:00", "CU0000000002", "", False)]
        kt = x7._kiem_thung(thung, luot, set().union(*(xj.cac_khoa(o[1]) for o in self.rows[1:])))
        self.assertEqual(kt[0]["nghi_sot"], ["SOT000000009"])
        self.assertEqual(kt[0]["dong"], 6)

    def test_tab_chuyen_ma_o_cot_phu(self):
        tabs = {"H9 08/12/26 - 554.5": [["Ngày đóng chuyến", "Trackings", "Loại Hàng", "Số Kg", "Trackings phụ"],
                                         ["", "Thùng 1"],
                                         ["03/12/2026 19:01:24", "Khach A", "ghi chu", "",
                                          "1001910570160009720600860011609330"]]}
        ds = x7.doc_chuyen(tabs, list(tabs))
        self.assertEqual(ds[0]["track_dong"], "1001910570160009720600860011609330")


class TestVeVn(unittest.TestCase):
    HOM_NAY = dt.date(2026, 12, 30)

    def setUp(self):
        rows = [["2026-11-17", "", "V62+H2+H3 - 7121", "YW51171399"],
                ["2026-10-23", "", "V54 - 7121", "R60582E3866"],
                ["", "", "V54 - 7121", "R60582E3866"],                   # dòng lặp cùng mã: tính là 1
                ["2026-11-17", "", "V62+H2+H3 - 7121", "E1090E43912"],
                ["2027-12-21", "", "V73 - 7121 -3-2", "1Z1Y403EYW10618445"],   # ngày tương lai
                ["2026-12-26", "", "V74 - 7121", "886262"],
                ["2026-12-26", "", "V74 - 7121", "1Z882677YW67971978"],
                ["2026-11-26", "", "V65+H6- 7121", "1NSCX0507029170"],
                ["2026-06-26", "", "V35 - 7121", "420970303000"]]
        cua_ta = ["1Z1BE584YW51171399", "C12215229886262", "9886262", "886262", "971978"]
        self.vn = ve_vn.dung(rows, cua_ta, hom_nay=self.HOM_NAY)

    def test_ten_chuyen(self):
        self.assertEqual(ve_vn.ten_chuyen("V73 - 7121 -3-2"), "V73")
        self.assertEqual(ve_vn.ten_chuyen("V65+H6- 7121"), "V65+H6")
        self.assertEqual(ve_vn.ten_chuyen("V7+V8-7121"), "V7+V8")

    def test_ngay_loi(self):
        v = ve_vn.tim(self.vn, "1Z1Y403EYW10618445")
        self.assertEqual(v[1], "V73")
        self.assertIsNone(v[0])
        self.assertIn("ngày VN lỗi", ve_vn.note(v))

    def test_wm(self):
        v, cach, _ = ve_vn.tim_chi_tiet(self.vn, "R60582")
        self.assertEqual((v[1], cach), ("V54", "wm"))
        self.assertEqual(ve_vn.tim(self.vn, "E43912")[2], "E1090E43912")

    def test_duoi_vn_ngan(self):
        v, cach, _ = ve_vn.tim_chi_tiet(self.vn, "1Z1BE584YW51171399")
        self.assertEqual((v[2], cach), ("YW51171399", "duoi"))

    def test_duoi_vn_dai_can_ngay(self):
        # 971978 (6 số): chỉ khớp khi ngày về VN sau ngày scan
        self.assertIsNone(ve_vn.tim(self.vn, "971978"))
        v = ve_vn.tim(self.vn, "971978", ngay_scan=dt.date(2026, 12, 15))
        self.assertEqual(v[2], "1Z882677YW67971978")
        self.assertIsNone(ve_vn.tim(self.vn, "971978", ngay_scan=dt.date(2026, 12, 27)))

    def test_duoi_khong_duy_nhat_phia_ta(self):
        # VN "886262": phía ta có C12215229886262, 9886262, 886262 -> không đoán
        self.assertIsNone(ve_vn.tim(self.vn, "C12215229886262", ngay_scan=dt.date(2026, 12, 15)))

    def test_chi_zip_khong_khop(self):
        self.assertIsNone(ve_vn.tim(self.vn, "420970303000420970303000"))

    def test_lech_ky_tu_khong_tu_khop(self):
        self.assertIsNone(ve_vn.tim(self.vn, "1LSCXO507029170"))


class TestNghiTrung(unittest.TestCase):
    def test_lech_1_2_ky_tu(self):
        cm = nghi_trung.ChiMuc()
        cm.them("1NSCX0507029170", "về VN V65+H6")
        cm.them("tba337009528222", "chuyến V69")
        cm.them("420972069205590333340434020708", "chuyến V76")
        cm.them("9622080430005032557700546372392447", "chuyến V75")
        self.assertEqual(cm.tim("1LSCXO507029170"), [("1NSCX0507029170", "về VN V65+H6")])
        self.assertEqual(cm.tim("TBA336809528222"), [("tba337009528222", "chuyến V69")])
        self.assertEqual(cm.tim("4209720678549205590333348434020708")[0][0], "420972069205590333340434020708")
        self.assertEqual(cm.tim("9622080430005032557700546372392455"), [])    # lệch ở 4 số cuối: nhãn liền số
        self.assertEqual(cm.tim("1NSCX0507029170"), [])                         # chính nó

    def test_ma_ngan_lech_1(self):
        # 34411453 (đuôi 7: 4411453) ↔ "Không scan" 4111453: trước khớp đuôi 5 số, giờ chỉ nghi trùng
        cm = nghi_trung.ChiMuc()
        cm.them("4111453", "chuyến V60")
        self.assertEqual(cm.tim("34411453"), [("4111453", "chuyến V60")])
        self.assertEqual(cm.tim("34411459"), [])                                # lệch 2 ký tự
        self.assertEqual(cm.tim("94111453"), [])                                # trùng hẳn đuôi 7: không phải lệch
        self.assertEqual(cm.tim("34411400"), [])                                # lệch > 1


class TestVetDuoi(unittest.TestCase):
    def test_ma_lap_2_tab_chuyen_tinh_1(self):
        d = lambda **k: {"tracking": "", "note": "", "ngay_ve_kho": "", "tracking_doi": "", "kho": "", "chuyen": "",
                         "ngay_dong": "", "track_dong": "", "repack1": "", "repack2": "", "thung": "", "noname": "",
                         "mau": "", "cach_khop": ""} | k
        ra = [d(tracking="889751", kho="1038", chuyen=xj.CHUA_XEP, ngay_ve_kho="09/12/2026 14:33:41"),
              d(note=xj.KHONG_SCAN, chuyen="V73", ngay_dong="10/12/2026 10:41:42", track_dong="1Z65A5640371889751"),
              d(note=xj.KHONG_SCAN, chuyen="V73-1", ngay_dong="10/12/2026 10:41:42", track_dong="1Z65A5640371889751")]
        kq = vet_duoi.vet(ra)
        self.assertEqual(kq["theo_n"][6], 1)
        self.assertEqual([r["chuyen"] for r in ra], ["V73", "V73-1"])
        self.assertEqual(ra[0]["note"], "khớp đuôi 6 số, mã đủ: 1Z65A5640371889751")

    def test_toi_thieu_6_so(self):
        self.assertNotIn(5, vet_duoi.CAC_N)


if __name__ == "__main__":
    unittest.main()
