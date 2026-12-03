#!/bin/sh
# Chạy bộ kiểm thử F3548 của InterUSS (uss_qualifier) với USS của B1 trong môi trường thử cục bộ InterUSS.
#
# Cần sẵn: các container của interuss/monitoring `build/dev/run_locally.sh` (DSS, dummy-oauth, mock_uss) trên mạng
# interop_ecosystem_network; ảnh B1 (Dockerfile của repo); PostgreSQL của B1 (docker compose, dịch vụ db).
#   TEST_CERTS=<monitoring>/build/test-certs  thư mục có auth2.pem (khoá công khai của dummy-oauth)
#   OUT=<thư mục kết quả>
# B1 chạy trong container b1-uss, tên máy scdsc.b1.localutm, CSDL mới b1_ussq mỗi lần chạy.
set -eu
REPO=$(cd "$(dirname "$0")/../.." && pwd)
OUT=${OUT:-$REPO/.dev/uss_qualifier}
IMAGE=${B1_IMAGE:-b1-api:dev}
DB=${B1_DB_CONTAINER:-b1_tn_local_utm-db-1}
: "${TEST_CERTS:?đặt TEST_CERTS tới thư mục build/test-certs của interuss/monitoring}"
mkdir -p "$OUT/output" "$OUT/cache"
docker exec "$DB" psql -U b1 -d postgres -qc 'DROP DATABASE IF EXISTS b1_ussq WITH (FORCE)' -c 'CREATE DATABASE b1_ussq'
docker rm -f b1-uss >/dev/null 2>&1 || true
docker run -d --name b1-uss --hostname scdsc.b1.localutm --network interop_ecosystem_network \
  --sysctl net.ipv4.ip_unprivileged_port_start=0 \
  -v "$REPO/b1:/app/b1:ro" -v "$REPO/config:/app/config:ro" -v "$TEST_CERTS:/certs:ro" \
  -e B1_DATABASE_URL="postgresql+psycopg://b1:b1@$DB:5432/b1_ussq" -e B1_SIGNING_KEY_FILE=/tmp/b1_signing_key.pem \
  -e B1_RECORDS_DIR=/tmp/records -e B1_JWKS_URL=http://localhost:1/none \
  -e B1_USS_ENABLED=true -e B1_USS_TEST_INTERFACE=true -e B1_DSS_URL=http://dss1.uss1.localutm \
  -e B1_USS_BASE_URL=http://scdsc.b1.localutm -e B1_USS_AUTH_KIND=dummy \
  -e B1_USS_TOKEN_URL=http://oauth.authority.localutm:8085/token -e B1_USS_CLIENT_ID=uss_b1 \
  -e B1_USS_PUBLIC_KEY_FILE=/certs/auth2.pem \
  "$IMAGE" sh -c 'sleep 3; exec uvicorn --factory b1.app:create_app --host 0.0.0.0 --port 80' >/dev/null
docker network connect "$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$DB" | awk '{print $1}')" b1-uss
timeout 60 sh -c 'until docker logs b1-uss 2>&1 | grep -q "Uvicorn running"; do sleep 1; done'
docker rm -f uss_qualifier >/dev/null 2>&1 || true
docker run --name uss_qualifier --rm --network interop_ecosystem_network \
  -u "$(id -u):$(id -g)" -e PYTHONUNBUFFERED=1 \
  -e 'AUTH_SPEC=DummyOAuth(http://oauth.authority.localutm:8085/token,uss_qualifier)' \
  -e 'AUTH_SPEC_2=DummyOAuth(http://oauth.authority.localutm:8085/token,uss_qualifier_2)' \
  -v "$REPO/tools/uss_qualifier/b1_f3548.yaml:/app/monitoring/uss_qualifier/configurations/dev/b1_f3548.yaml:ro" \
  -v "$OUT/output:/app/monitoring/uss_qualifier/output" -v "$OUT/cache:/app/monitoring/uss_qualifier/.templates_cache" \
  -w /app/monitoring/uss_qualifier interuss/monitoring:latest uv run main.py --config configurations.dev.b1_f3548
echo "Kết quả: $OUT/output/b1_f3548/gate3/b1.html"
