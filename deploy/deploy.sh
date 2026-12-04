#!/usr/bin/env bash
# Cập nhật một bản khomy trên VPS (chạy bằng root):
#   bash /opt/khomy/<ban>/deploy/deploy.sh staging   -> nhánh dev,  DB khomy_staging, web 8091
#   bash /opt/khomy/<ban>/deploy/deploy.sh prod      -> nhánh main, DB khomy,         web 8092
# Các bước: git pull đúng nhánh -> pip install -> chạy sql/NNN_*.sql theo thứ tự -> restart web
#           (prod chạy thêm khomy.xu_ly).
set -euo pipefail

die() { echo "LỖI: $*" >&2; exit 1; }

# Cả chương trình nằm trong hàm main: bash đọc hết hàm trước khi chạy, nên git pull
# có sửa chính file này giữa chừng cũng không sao.
main() {
  local ban="${1:-}" nhanh db_dung
  case "$ban" in
    staging) nhanh=dev;  db_dung=khomy_staging ;;
    prod)    nhanh=main; db_dung=khomy ;;
    *) die "dùng: $0 staging|prod" ;;
  esac

  cd "/opt/khomy/$ban" || die "không có thư mục /opt/khomy/$ban"
  [ -f .env ] || die "thiếu /opt/khomy/$ban/.env"

  local url db
  url=$(grep '^KHOMY_DATABASE_URL=' .env | cut -d= -f2- | tr -d '"')
  db=$(sed -n 's/.*dbname=\([^ ]*\).*/\1/p' <<<"$url")
  # Chặn nhầm: bản thử không bao giờ được chạy migration lên DB thật và ngược lại.
  [ "$db" = "$db_dung" ] || die "$ban phải dùng DB '$db_dung' nhưng .env đang là '$db' -> dừng"

  echo "== [$ban] git pull nhánh $nhanh"
  git fetch -q origin
  git checkout -q "$nhanh"
  git pull -q --ff-only origin "$nhanh"
  git log --oneline -1

  echo "== [$ban] pip install"
  venv/bin/pip install -q -r requirements.txt

  echo "== [$ban] migration (DB $db)"
  local f
  for f in sql/[0-9][0-9][0-9]_*.sql; do
    echo "   $f"
    psql "$url" -q -v ON_ERROR_STOP=1 -f "$f"
  done

  echo "== [$ban] restart web"
  systemctl restart "khomy-web@$ban"
  sleep 2
  systemctl is-active --quiet "khomy-web@$ban" || die "khomy-web@$ban không chạy, xem: journalctl -u khomy-web@$ban -n 50"

  if [ "$ban" = prod ]; then
    echo "== [$ban] xử lý bước 2"
    venv/bin/python -m khomy.xu_ly
  fi

  echo "== [$ban] xong"
}

main "$@"
exit
