#!/bin/sh
# Bước 8f: chạy lại AT-01…AT-13 trên bản sao số từ một commit, mỗi bài trên một CSDL mới, xuất biên bản vào docs/acceptance/v1/.
#
#   tools/v1_acceptance.sh [bài ...]      # mặc định: at01-04 at03 at06 at02-07-08 at11-12 at09 at10 at13 at05
#
# Cần sẵn: PostgreSQL của B1 (docker compose, dịch vụ db) ở localhost:5432; MQTT 5 ở localhost:1883; cổng vào TLS 1.3 hai chiều
# ở localhost:8443 chuyển tới 127.0.0.1:8011 (config/ingress, chứng thư .dev/ingress); với AT-05 thêm môi trường thử InterUSS
# (xem tools/uss_qualifier/run.sh, TEST_CERTS). B1 chạy ở cổng 8011 với bên cấp danh tính giả lập (tools/dev_token.py).
set -u
REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO"
OUT=${OUT:-docs/acceptance/v1}
LOG=${LOGDIR:-${TMPDIR:-/tmp}/b1-v1}
DBC=${B1_DB_CONTAINER:-b1_tn_local_utm-db-1}
PG=postgresql+psycopg://b1:b1@localhost:5432
mkdir -p "$OUT" "$LOG"
[ -f .dev/jwks.json ] || python3 tools/dev_token.py --sub init >/dev/null
export B1_JWKS_FILE=.dev/jwks.json B1_OIDC_ISSUER=https://idp.b1.local/realms/b1
export B1_MQTT_URL=mqtt://localhost:1883 B1_MAVLINK_UDP_PORT=14560
RESULTS=$OUT/results.txt


fresh_db() {  # $1: tên CSDL
  docker exec "$DBC" psql -U b1 -d postgres -qc "DROP DATABASE IF EXISTS $1 WITH (FORCE)" -c "CREATE DATABASE $1" >/dev/null
  export B1_DATABASE_URL="$PG/$1"
}

start_b1() {  # $1: tên CSDL; biến môi trường thêm đặt trước khi gọi
  fresh_db "$1"
  export B1_RECORDS_DIR="$LOG/records-$1" B1_SIGNING_KEY_FILE="$LOG/signing-$1.pem"
  uvicorn --factory b1.app:create_app --port 8011 > "$LOG/b1-$1.log" 2>&1 &
  B1_PID=$!
  timeout 60 sh -c 'until curl -sf http://localhost:8011/v1/signing-keys >/dev/null; do sleep 1; done'
}

stop_b1() {
  kill "$B1_PID" 2>/dev/null; wait "$B1_PID" 2>/dev/null
}

record() {  # $1: bài, $2: mã thoát
  echo "$1 exit=$2 $(date -u +%FT%TZ)" | tee -a "$RESULTS"
}

run() {
  case "$1" in
    at01-04)    start_b1 b1_v1_at01; python tools/at_step2_twin.py --base http://localhost:8011 --out "$OUT/at01-at04"; r=$?; stop_b1 ;;
    at03)       start_b1 b1_v1_at03; python tools/at_step3_twin.py --base http://localhost:8011 --out "$OUT/at03"; r=$?; stop_b1 ;;
    at06)       start_b1 b1_v1_at06; python tools/at_step4_twin.py --base http://localhost:8011 --out "$OUT/at06"; r=$?; stop_b1 ;;
    at02-07-08) start_b1 b1_v1_at5; python tools/at_step5_twin.py --base http://localhost:8011 --out "$OUT/at02-at07-at08"; r=$?; stop_b1 ;;
    at11-12)    B1_RECORDS_SETTLE_S=5 start_b1 b1_v1_at6; python tools/at_step6_twin.py --base http://localhost:8011 --img "$OUT/img" \
                  --out "$OUT/at11-at12"; r=$?; stop_b1 ;;
    at09)       fresh_db b1_v1_at09; python tools/at_step7_twin.py --port 8011 --out "$OUT/at09"; r=$? ;;
    at10)       python tools/at10_twin.py --admin-url "$PG/postgres" --logdir "$LOG" --out "$OUT/at10"; r=$? ;;
    at13)       python tools/at13_twin.py --base 6606639~1 --head 6606639 --out "$OUT/at13"; r=$? ;;
    at05)       : "${TEST_CERTS:?đặt TEST_CERTS cho AT-05}"
                ip=$(B1_ONLY=1 sh tools/uss_qualifier/run.sh | sed -n 's#^B1: ##p')
                B1_DATABASE_URL="$PG/b1_ussq" python tools/at05_netrid_twin.py --base "$ip" --out "$OUT/at05.json"; r=$? ;;
    *) echo "không có bài $1"; r=2 ;;
  esac
  record "$1" "$r"
}

for t in ${*:-at01-04 at03 at06 at02-07-08 at11-12 at09 at10 at13 at05}; do
  run "$t"
done
cat "$RESULTS"
