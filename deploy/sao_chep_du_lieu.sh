#!/usr/bin/env bash
# Chép dữ liệu bản thật (DB khomy) sang bản thử (DB khomy_staging). Chạy bằng root:
#   bash /opt/khomy/staging/deploy/sao_chep_du_lieu.sh
# Các bước: dừng web staging -> xóa + tạo lại khomy_staging (OWNER khomy) -> pg_dump prod | psql staging
#           (nạp bằng role khomy) -> chạy migration của bản staging -> bật lại web staging.
# Chỉ đụng tới DB khomy_staging; DB khomy chỉ được đọc (pg_dump).
set -euo pipefail

DB_THU=khomy_staging     # tên cố định, script chỉ xóa đúng DB này
DB_THAT=khomy

die() { echo "LỖI: $*" >&2; exit 1; }
doc_url() { grep '^KHOMY_DATABASE_URL=' "$1" | cut -d= -f2- | tr -d '"'; }
ten_db()  { sed -n 's/.*dbname=\([^ ]*\).*/\1/p' <<<"$1"; }

main() {
  [ "$(id -u)" = 0 ] || die "chạy bằng root"
  local url_that url_thu
  url_that=$(doc_url /opt/khomy/prod/.env)
  url_thu=$(doc_url /opt/khomy/staging/.env)

  # Chặn cứng: tên DB phải đúng, khác là dừng ngay, chưa làm gì.
  [ "$(ten_db "$url_thu")" = "$DB_THU" ]   || die "DB trong staging/.env là '$(ten_db "$url_thu")', không phải $DB_THU -> dừng"
  [ "$(ten_db "$url_that")" = "$DB_THAT" ] || die "DB trong prod/.env là '$(ten_db "$url_that")', không phải $DB_THAT -> dừng"

  echo "== dừng web staging (bật lại khi script kết thúc, kể cả khi lỗi)"
  systemctl stop khomy-web@staging
  trap 'systemctl start khomy-web@staging' EXIT
  systemctl stop khomy-ingest@staging.service 2>/dev/null || true

  cd /tmp   # tránh cảnh báo của sudo -u postgres về thư mục hiện tại
  echo "== ngắt kết nối còn lại, xóa và tạo lại $DB_THU"
  sudo -u postgres psql -q -v ON_ERROR_STOP=1 -c \
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'khomy_staging' AND pid <> pg_backend_pid();" >/dev/null
  sudo -u postgres dropdb --if-exists khomy_staging
  sudo -u postgres createdb -O khomy khomy_staging

  echo "== chép dữ liệu $DB_THAT -> $DB_THU (nạp bằng role khomy)"
  pg_dump --no-owner --no-acl "$url_that" | psql "$url_thu" -q -v ON_ERROR_STOP=1 >/dev/null

  echo "== migration của bản staging"
  cd /opt/khomy/staging
  local f
  for f in sql/[0-9][0-9][0-9]_*.sql; do
    echo "   $f"
    psql "$url_thu" -q -v ON_ERROR_STOP=1 -f "$f"
  done

  echo "== so số dòng raw_dong / ket_qua"
  local u
  for u in "$url_that" "$url_thu"; do
    psql "$u" -tA -c "SELECT current_database(), (SELECT count(*) FROM raw_dong), (SELECT count(*) FROM ket_qua)"
  done
  echo "== xong"
}

main "$@"
exit
