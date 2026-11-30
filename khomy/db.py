"""Ghi dữ liệu vào Postgres (database khomy) bằng psycopg 3."""
import psycopg

from . import config


def ket_noi():
    return psycopg.connect(config.DATABASE_URL, autocommit=False)


def khoa_chay(conn):
    """Tránh 2 lần kéo chạy chồng nhau (ví dụ bấm tay đúng lúc timer chạy)."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(73970001)")
        ok = cur.fetchone()[0]
    conn.commit()
    return ok


def ds_nguon(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT id, ten, kieu, spreadsheet_id, tai_khoan FROM nguon WHERE bat ORDER BY id")
        return cur.fetchall()


def bat_dau_lan_chay(conn):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO lan_chay DEFAULT VALUES RETURNING id")
        rid = cur.fetchone()[0]
    conn.commit()
    return rid


def ket_thuc_lan_chay(conn, rid, trang_thai, ghi_chu):
    with conn.cursor() as cur:
        cur.execute("UPDATE lan_chay SET ket_thuc = now(), trang_thai = %s, ghi_chu = %s WHERE id = %s",
                    (trang_thai, ghi_chu, rid))
    conn.commit()


def van_tay_hien_tai(conn, nguon_id):
    with conn.cursor() as cur:
        cur.execute("SELECT tab, dau_van_tay FROM raw_tab WHERE nguon_id = %s", (nguon_id,))
        return dict(cur.fetchall())


def ghi_tab(conn, nguon_id, tab, rows, van_tay):
    """Thay toàn bộ dữ liệu của một tab trong một giao dịch (lỗi giữa chừng thì giữ nguyên bản cũ)."""
    so_cot = max((len(o) for _, o in rows), default=0)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM raw_dong WHERE nguon_id = %s AND tab = %s", (nguon_id, tab))
        with cur.copy("COPY raw_dong (nguon_id, tab, dong, o) FROM STDIN") as cp:
            for dong, o in rows:
                cp.write_row((nguon_id, tab, dong, o))
        cur.execute("""
            INSERT INTO raw_tab (nguon_id, tab, so_dong, so_cot, dau_van_tay, cap_nhat_luc, kiem_tra_luc)
            VALUES (%s, %s, %s, %s, %s, now(), now())
            ON CONFLICT (nguon_id, tab) DO UPDATE SET so_dong = EXCLUDED.so_dong, so_cot = EXCLUDED.so_cot,
                dau_van_tay = EXCLUDED.dau_van_tay, cap_nhat_luc = now(), kiem_tra_luc = now()""",
                    (nguon_id, tab, len(rows), so_cot, van_tay))
    conn.commit()


def danh_dau_da_kiem_tra(conn, nguon_id, tab):
    with conn.cursor() as cur:
        cur.execute("UPDATE raw_tab SET kiem_tra_luc = now() WHERE nguon_id = %s AND tab = %s", (nguon_id, tab))
    conn.commit()


def xoa_tab(conn, nguon_id, tab):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM raw_dong WHERE nguon_id = %s AND tab = %s", (nguon_id, tab))
        cur.execute("DELETE FROM raw_tab WHERE nguon_id = %s AND tab = %s", (nguon_id, tab))
    conn.commit()


def ghi_nhat_ky_tab(conn, rid, nguon_id, tab, so_dong, thay_doi, ket_qua):
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO lan_chay_tab (lan_chay_id, nguon_id, tab, so_dong, thay_doi, ket_qua)
                       VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (rid, nguon_id, tab, so_dong, thay_doi, ket_qua))
    conn.commit()


def don_nhat_ky(conn, giu_ngay=30):
    """Giữ nhật ký 30 ngày gần nhất."""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM lan_chay WHERE bat_dau < now() - make_interval(days => %s)", (giu_ngay,))
    conn.commit()
