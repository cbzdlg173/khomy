"""Chuẩn bị dữ liệu tab trước khi lưu: hàm thuần, không gọi Google hay database (để test được)."""
import datetime as dt
import hashlib
import json

_EPOCH = dt.date(1899, 12, 30)  # ngày 0 của Google Sheets


def serial_to_iso(v):
    """Số ngày kiểu Google Sheets -> 'yyyy-mm-dd'. Trả None nếu không phải số."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        return (_EPOCH + dt.timedelta(days=int(v))).isoformat()
    except OverflowError:
        return None


def _sach(o):
    s = "" if o is None else str(o)
    return s.replace("\x00", "")  # Postgres không lưu được ký tự NUL; giữ nguyên ký tự ẩn \x1d của máy scan


def chuan_bi_tab(values, cot_ngay_serial=None):
    """values: danh sách dòng (mỗi dòng là list ô, đúng chữ hiển thị) từ Sheets API.
    cot_ngay_serial: (tuỳ chọn) list giá trị gốc của cột A - dùng cho file VN, thay ô A bằng ngày yyyy-mm-dd
    để không phụ thuộc định dạng hiển thị tháng/ngày.
    Trả về list (số_dòng, [ô...]) - bỏ dòng trống hoàn toàn, bỏ ô trống ở cuối dòng."""
    out = []
    for i, row in enumerate(values or []):
        o = [_sach(x) for x in row]
        if cot_ngay_serial is not None and i < len(cot_ngay_serial):
            iso = serial_to_iso(cot_ngay_serial[i])
            if iso:
                if o:
                    o[0] = iso
                else:
                    o = [iso]
        while o and o[-1] == "":
            o.pop()
        if o:
            out.append((i + 1, o))
    return out


def dau_van_tay(rows):
    """md5 nội dung tab - đổi khi có bất kỳ ô nào thay đổi."""
    h = hashlib.md5()
    for dong, o in rows:
        h.update(json.dumps([dong, o], ensure_ascii=False).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()
