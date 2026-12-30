"""Khớp đuôi vét (chốt 05/12/2026): chạy SAU mọi luật khớp, riêng cho từng file (Jen, 7939), trên bảng kết quả.

- A = dòng chuyến còn "Không scan" (mã ở track_dong); B = hàng kho còn "Chưa xếp chuyến" (theo tracking;
  bỏ kiện tách, dòng "Tracking đổi của…", dòng không tracking, Kho "7939 → Jen").
- n = 10, 9, 8, 7, 6 (tối thiểu 6 số, sửa 30/12/2026): đuôi n ký tự (chuan: bỏ ký tự ẩn, viết hoa). Ghép khi đuôi trùng và DUY NHẤT ở cả hai phía
  (chỉ xét mã dài ≥ n), ngày đóng chuyến không trước ngày về kho quá 1 ngày. Ghép xong bỏ cả hai rồi mới xét n kế.
- Dòng B được ghép: chuyến / ngày đóng / track đóng chuyến / thùng theo dòng A, Note "khớp đuôi N số, mã đủ: …"
  (mã dài hơn trong hai mã, thêm 30/12/2026),
  mau "duoi_vet" (+ gio_tren nếu dòng A lấy giờ dòng trên), cach_khop "duoi_vet". Dòng A bị bỏ.
  7939 có thể có nhiều dòng (lượt scan) cho cùng tracking: sửa mọi dòng; dòng "Tracking đổi của…" đi kèm cũng sửa.
- Cùng một mã ở nhiều dòng A (vd V73 và V73-3) chỉ tính là 1 khi xét duy nhất (30/12/2026); dòng B nhận chuyến của
  dòng A đầu, mỗi dòng A còn lại thêm một bản sao dòng B ngay dưới (như khớp đúng mã ở 2 tab chuyến).
"""
import datetime as dt

from .xu_ly_jen import CHUA_XEP, KHONG_SCAN, chuan, doc_ngay
from .xu_ly_7939 import KHO_GIAO_JEN

DOI = "Tracking đổi của "
CAC_N = (10, 9, 8, 7, 6)


def _ngay(s):
    d = doc_ngay(s)
    return d.date() if d else None


def vet(ra):
    """Sửa ra tại chỗ (bỏ dòng A đã ghép). Trả {"theo_n": {n: số cặp}, "cap": [(n, mã kho, mã chuyến, chuyến)]}."""
    a = [r for r in ra if r["note"] == KHONG_SCAN and chuan(r["track_dong"])]
    b = {}                                      # tracking chuẩn -> các dòng (lượt scan) chưa xếp
    for r in ra:
        if (r["chuyen"] == CHUA_XEP and r["tracking"] and r["cach_khop"] != "tach"
                and not r["note"].startswith(DOI) and r["kho"] != KHO_GIAO_JEN):
            b.setdefault(chuan(r["tracking"]), []).append(r)
    theo_n, cap, bo_a, them = {}, [], set(), {}
    for n in CAC_N:
        da = {}
        for r in a:
            if id(r) not in bo_a and len(k := chuan(r["track_dong"])) >= n:
                da.setdefault(k[-n:], []).append(r)
        db = {}
        for k in b:
            if len(k) >= n:
                db.setdefault(k[-n:], []).append(k)
        dem = 0
        for duoi, ds_a in da.items():
            ds_b = db.get(duoi, [])
            if len({chuan(r["track_dong"]) for r in ds_a}) != 1 or len(ds_b) != 1:
                continue
            ra_a, kb = ds_a[0], ds_b[0]
            dong, ve = _ngay(ra_a["ngay_dong"]), min((_ngay(r["ngay_ve_kho"]) for r in b[kb] if _ngay(r["ngay_ve_kho"])),
                                                      default=None)
            if not dong or not ve or dong < ve - dt.timedelta(days=1):
                continue
            moi = {"chuyen": ra_a["chuyen"], "ngay_dong": ra_a["ngay_dong"], "track_dong": ra_a["track_dong"],
                   "thung": ra_a["thung"], "cach_khop": "duoi_vet",
                   "mau": "duoi_vet" + (" gio_tren" if "gio_tren" in ra_a["mau"] else "")}
            sua = b[kb]
            moi["note"] = f"khớp đuôi {n} số, mã đủ: " + max(ra_a["track_dong"], sua[0]["tracking"], key=len)
            del b[kb]
            ten, id_sua = {r["tracking"] for r in sua}, {id(r) for r in sua}
            for r in ra:                        # dòng hàng + dòng "Tracking đổi của …" đi kèm
                if id(r) in id_sua or (r["note"].startswith(DOI) and r["note"][len(DOI):] in ten and r["chuyen"] == CHUA_XEP):
                    r.update(moi, note=r["note"] if r["note"].startswith(DOI) else moi["note"],
                             repack1=r["repack1"] or ra_a.get("repack1", ""))
            bo_a.update(id(r) for r in ds_a)
            chinh = next((r for r in sua if not r["note"].startswith(DOI)), sua[0])
            for a2 in ds_a[1:]:                 # cùng mã ở tab chuyến khác (V73-3): thêm bản sao dòng B
                them.setdefault(id(chinh), []).append(dict(chinh, chuyen=a2["chuyen"], ngay_dong=a2["ngay_dong"],
                                                           track_dong=a2["track_dong"], thung=a2["thung"]))
            cap.append((n, sua[0]["tracking"], ra_a["track_dong"], ra_a["chuyen"]))
            dem += 1
        theo_n[n] = dem
    moi = []
    for r in ra:
        if id(r) not in bo_a:
            moi.append(r)
            moi += them.get(id(r), [])
    ra[:] = moi
    return {"theo_n": theo_n, "cap": cap}
