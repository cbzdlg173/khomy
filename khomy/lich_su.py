"""So dòng cũ / dòng mới của một nguồn: giữ 'lần đầu thấy', tìm dòng bị kho xóa. Hàm thuần (test được)."""
import re
from collections import defaultdict

_NGAY = re.compile(r"^\d{1,4}[/-]\d{1,2}[/-]\d{1,4}")
_SO_THAP_PHAN = re.compile(r"^\d+[.,]\d+$")


def ma_trong_dong(o):
    """Các ô trông giống mã tracking: không có dấu cách, dài >= 8, có chữ số, không phải ngày / số cân."""
    out = []
    for x in o:
        s = (x or "").replace("\x1d", "").strip().upper()
        if len(s) < 8 or " " in s or not any(c.isdigit() for c in s):
            continue
        if _NGAY.match(s) or _SO_THAP_PHAN.match(s):
            continue
        out.append(s)
    return out


def so_sanh(dong_cu, tab_moi, tab_thay_doi, now):
    """
    dong_cu:      list (tab, dong, o, lan_dau_thay) - toàn bộ dòng đang lưu của nguồn
    tab_moi:      {tab: [(dong, o), ...]} - toàn bộ dòng vừa đọc của nguồn (mọi tab)
    tab_thay_doi: tập tab cần ghi lại (nội dung khác / tab mới / tab bị xóa)
    Trả về:
      ghi:  {tab: [(dong, o, lan_dau_thay), ...]} cho các tab cần ghi lại
      xoa:  list (tab, dong, o, ma, lan_dau_thay, con_o_tab) - dòng bị xóa khỏi tab của nó
            (không còn mã tracking nào của dòng trong CÙNG tab; con_o_tab = các tab khác vẫn còn mã đó,
             vd xóa dòng scan nhập sau khi đã đóng chuyến -> còn ở tab chuyến; rỗng = mất hẳn khỏi file)
    """
    # dòng cũ của các tab cần ghi lại, theo nội dung (để giữ 'lần đầu thấy' khi dòng chỉ bị dời chỗ)
    cu_theo_noi_dung = defaultdict(list)
    ma_lan_dau = {}
    for tab, dong, o, t in dong_cu:
        for m in ma_trong_dong(o):
            if m not in ma_lan_dau or (t and t < ma_lan_dau[m]):
                ma_lan_dau[m] = t
        if tab in tab_thay_doi:
            cu_theo_noi_dung[(tab, tuple(o))].append([dong, t, False])

    ma_o_tab = defaultdict(set)      # mã -> các tab đang có mã đó
    for tab, rows in tab_moi.items():
        for _, o in rows:
            for m in ma_trong_dong(o):
                ma_o_tab[m].add(tab)

    ghi = {}
    for tab in tab_thay_doi:
        if tab not in tab_moi:
            continue
        out = []
        for dong, o in tab_moi[tab]:
            t = None
            for c in cu_theo_noi_dung.get((tab, tuple(o)), []):
                if not c[2]:
                    c[2] = True
                    t = c[1]
                    break
            if t is None:
                cac_t = [ma_lan_dau[m] for m in ma_trong_dong(o) if ma_lan_dau.get(m)]
                t = min(cac_t) if cac_t else now
            out.append((dong, o, t))
        ghi[tab] = out

    xoa = []
    for (tab, o), ds in cu_theo_noi_dung.items():
        for dong, t, da_dung in ds:
            if da_dung:
                continue
            ma = ma_trong_dong(o)
            if not ma or any(tab in ma_o_tab.get(m, ()) for m in ma):
                continue          # không có mã, hoặc mã vẫn còn trong cùng tab (chỉ bị dời / sửa ô khác)
            con_o = sorted({x for m in ma for x in ma_o_tab.get(m, ())})
            xoa.append((tab, dong, list(o), ma, t, con_o))
    return ghi, xoa
