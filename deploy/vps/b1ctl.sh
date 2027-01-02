#!/usr/bin/env bash
# Cài và vận hành trung tâm B1 trên một máy chủ (VPS) Ubuntu 22.04/24.04. Hướng dẫn đầy đủ: deploy/vps/README.md.
#
#   sudo deploy/vps/b1ctl.sh install --domain b1.vidu.vn --email it@vidu.vn   # Let's Encrypt (cần DNS trỏ về máy)
#   sudo deploy/vps/b1ctl.sh install --domain b1.thu.local --self-signed       # chưa có tên miền: chứng chỉ tự ký
#   sudo deploy/vps/b1ctl.sh admin-user ks-cntt "Họ tên kỹ sư CNTT"              # tài khoản quản trị B1 đầu tiên
#   sudo deploy/vps/b1ctl.sh station RIS-1                                       # gói cấu hình cho máy trạm RIS-1
#   sudo deploy/vps/b1ctl.sh customer kh-abc [--org <mã tổ chức B1>]            # chứng chỉ, tài khoản máy telemetry của khách
#   sudo deploy/vps/b1ctl.sh wg-peer gcs-kh-abc                                  # cấu hình WireGuard cho trạm điều khiển (MAVLink)
#   sudo deploy/vps/b1ctl.sh uss-client uss-kh-abc uss.kh-abc.vn                 # USS của khách gọi DSS và USS của B1
#   sudo deploy/vps/b1ctl.sh backup-setup --repo s3:https://… --key-id … --secret-file …   # hoặc --local (tạm, chỉ trên máy)
#   sudo deploy/vps/b1ctl.sh user kh.a "Họ tên" --role customer_operator --org "Công ty A" [--customer-profile operator]
#   sudo deploy/vps/b1ctl.sh test-users                                         # mỗi vai trò một tài khoản thử, mật khẩu ở /etc/b1/out/users.tsv
#   sudo deploy/vps/b1ctl.sh mfa off | on                                       # tạm cho đăng nhập chỉ bằng mật khẩu / bật lại OTP
#   sudo deploy/vps/b1ctl.sh session long | default                            # thử nghiệm: phiên 30 ngày, giữ qua lúc đóng trình duyệt / mặc định
#   sudo deploy/vps/b1ctl.sh status | up | down | logs [dịch vụ] | update
#
# Bí mật nằm ở /etc/b1 (vps.env, secrets/ chỉ root đọc), không bao giờ trong kho mã. Lệnh nào cũng chạy lại được (không tạo trùng).
set -euo pipefail

REPO=$(cd "$(dirname "$0")/../.." && pwd)
VPS="$REPO/deploy/vps"
ETC=/etc/b1
ENVF=$ETC/vps.env
PKI=$ETC/pki
OUT=$ETC/out
WG_NET=10.8.0
log() { printf '\033[1;32m[b1]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[b1] lỗi:\033[0m %s\n' "$*" >&2; exit 1; }
need_root() { [ "$(id -u)" = 0 ] || die "chạy bằng sudo"; }
rand() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "${1:-32}"; }
compose() { docker compose --env-file "$ENVF" -f "$VPS/docker-compose.yml" "$@"; }
envget() { grep -E "^$1=" "$ENVF" | tail -1 | cut -d= -f2-; }
envset() { if grep -qE "^$1=" "$ENVF"; then sed -i "s|^$1=.*|$1=$2|" "$ENVF"; else echo "$1=$2" >> "$ENVF"; fi; }

# ---------------------------------------------------------------- gói hệ điều hành
install_packages() {
  log "cài gói: docker, wireguard, ufw, certbot, restic"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq ca-certificates curl openssl python3 ufw wireguard-tools certbot restic cron qrencode >/dev/null
  if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
      > /etc/apt/sources.list.d/docker.list
    apt-get update -qq
    apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin >/dev/null
  fi
  systemctl enable --now docker >/dev/null 2>&1 || true
}

# ---------------------------------------------------------------- cấu hình, bí mật
init_env() {
  local domain=$1 mode=$2 email=$3
  install -d -m 700 "$ETC" "$ETC/secrets" "$ETC/tls" "$ETC/keycloak" "$ETC/mqtt" "$ETC/mqtt/certs" "$PKI" "$OUT"
  install -d /srv/b1/records /var/lib/b1 /mnt/b1-backup /var/www/certbot /var/log/b1
  if [ ! -f "$ENVF" ]; then
    log "sinh mật khẩu, khoá vào $ENVF"
    umask 077
    cat > "$ENVF" <<EOF
# Sinh bởi b1ctl.sh install. Giữ một bản ở két: mất tệp này là mất mật khẩu CSDL, Keycloak.
B1_DOMAIN=$domain
B1_TLS_MODE=$mode
B1_ACME_EMAIL=$email
B1_VERSION=local
B1_WG_ADDR=$WG_NET.1
B1_OWNER_DB_PASSWORD=$(rand)
B1_APP_DB_PASSWORD=$(rand)
B1_KEYCLOAK_DB_PASSWORD=$(rand)
B1_KEYCLOAK_ADMIN_PASSWORD=$(rand)
B1_METRICS_TOKEN=$(rand 40)
B1_UTM_JWKS_KID=chua-co
EOF
    umask 022
  else
    [ "$(envget B1_DOMAIN)" = "$domain" ] || die "$ENVF đã có tên miền $(envget B1_DOMAIN); muốn đổi thì sửa tệp đó"
  fi
  [ -f "$ETC/secrets/uss_client_secret" ] || (umask 077; rand 40 > "$ETC/secrets/uss_client_secret")
}

# ---------------------------------------------------------------- CA nội bộ, chứng chỉ
ca_make() {  # ca_make <tên> <CN>
  [ -f "$PKI/$1.pem" ] && return 0
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$PKI/$1.key" -out "$PKI/$1.pem" \
    -days 3650 -subj "/CN=$2/O=B1 Tay Ninh" -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" 2>/dev/null
  chmod 600 "$PKI/$1.key"
}
cert_issue() {  # cert_issue <ca> <thư mục> <tên tệp> <CN> <server|client> [SAN]
  local ca=$1 dir=$2 name=$3 cn=$4 kind=$5 san=${6:-}
  [ -f "$dir/$name.pem" ] && return 0
  local ext; ext=$(mktemp)
  if [ "$kind" = server ]; then
    printf "subjectAltName=%s\nextendedKeyUsage=serverAuth\nkeyUsage=critical,digitalSignature\nbasicConstraints=CA:FALSE\n" "$san" > "$ext"
  else
    printf "extendedKeyUsage=clientAuth\nkeyUsage=critical,digitalSignature\nbasicConstraints=CA:FALSE\n" > "$ext"
  fi
  openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$dir/$name.key" -out "$dir/$name.csr" \
    -subj "/CN=$cn/O=B1 Tay Ninh" 2>/dev/null
  openssl x509 -req -in "$dir/$name.csr" -CA "$PKI/$ca.pem" -CAkey "$PKI/$ca.key" -CAcreateserial \
    -out "$dir/$name.pem" -days 825 -extfile "$ext" 2>/dev/null
  rm -f "$dir/$name.csr" "$ext"
  chmod 600 "$dir/$name.key"
}

pki_init() {
  local d; d=$(envget B1_DOMAIN)
  log "CA nội bộ: server-ca (MQTT, chế độ tự ký), customer-ca (thiết bị khách), station-ca (trạm RIS)"
  ca_make server-ca "B1 Server CA"
  ca_make customer-ca "B1 Customer CA"
  ca_make station-ca "B1 Station CA"
  cp "$PKI/customer-ca.pem" "$ETC/tls/customer-ca.pem"
  cp "$PKI/station-ca.pem" "$ETC/tls/station-ca.pem"
  # Mosquitto: chứng chỉ máy chủ của CA nội bộ; cầu nối của B1 dùng chứng chỉ khách (customer-ca) CN b1-telemetry-bridge
  cert_issue server-ca "$ETC/mqtt/certs" server "$d" server "DNS:$d,DNS:mq.$d,DNS:mosquitto"
  cp "$PKI/customer-ca.pem" "$ETC/mqtt/certs/customer-ca.pem"
  install -d -m 700 "$ETC/secrets/pki"
  cert_issue customer-ca "$ETC/secrets/pki" b1-telemetry-bridge b1-telemetry-bridge client
  cp "$PKI/server-ca.pem" "$ETC/secrets/pki/server-ca.pem"
  [ -f "$ETC/mqtt/acl" ] || cat > "$ETC/mqtt/acl" <<'EOF'
# ACL Mosquitto theo CN chứng chỉ. b1ctl.sh customer thêm mục cho khách.
user b1-telemetry-bridge
topic read b1/v1/telemetry/+
topic read b1/v1/commands/+/ack
topic write b1/v1/commands/+
EOF
}

tls_setup() {
  local d mode email; d=$(envget B1_DOMAIN); mode=$(envget B1_TLS_MODE); email=$(envget B1_ACME_EMAIL)
  if [ "$mode" = self-signed ]; then
    log "chứng chỉ máy chủ tự ký cho $d, dss.$d (chế độ thử)"
    cert_issue server-ca "$ETC/tls" server "$d" server "DNS:$d,DNS:dss.$d"
  elif [ ! -f "/etc/letsencrypt/live/$d/fullchain.pem" ]; then
    log "xin chứng chỉ Let's Encrypt cho $d, dss.$d (cổng 80 phải mở, DNS phải trỏ về máy này)"
    compose stop ingress >/dev/null 2>&1 || true
    certbot certonly --standalone --non-interactive --agree-tos -m "$email" -d "$d" -d "dss.$d" \
      --deploy-hook "$VPS/b1ctl.sh tls-deploy"
  fi
  [ "$mode" = self-signed ] || tls_deploy
  # Kho CA cho B1, DSS khi gọi https: CA hệ thống, thêm CA nội bộ (MQTT, chế độ tự ký)
  cat /etc/ssl/certs/ca-certificates.crt "$PKI/server-ca.pem" > "$ETC/secrets/ca-bundle.pem"
}
tls_deploy() {  # gọi lại sau mỗi lần certbot gia hạn
  local d; d=$(envget B1_DOMAIN)
  install -m 644 "/etc/letsencrypt/live/$d/fullchain.pem" "$ETC/tls/server.pem"
  install -m 600 "/etc/letsencrypt/live/$d/privkey.pem" "$ETC/tls/server.key"
  docker exec b1-ingress nginx -s reload >/dev/null 2>&1 || true
}

signing_key() {
  local uid; uid=$(docker run --rm --entrypoint id "b1-api:$(envget B1_VERSION)" -u b1)
  if [ ! -f "$ETC/secrets/signing_key.pem" ]; then
    log "khoá ký ES256 của B1 (lệnh dừng, bản ghi cho phép cất cánh)"
    openssl ecparam -name prime256v1 -genkey -noout | openssl pkcs8 -topk8 -nocrypt -out "$ETC/secrets/signing_key.pem"
  fi
  if [ ! -f "$ETC/secrets/vapid.pem" ]; then
    # Tạo một lần, giữ qua update: đổi khoá thì mọi điện thoại đã đăng ký nhận thông báo đẩy phải đăng ký lại
    log "khoá VAPID cho thông báo đẩy (Web Push)"
    openssl ecparam -name prime256v1 -genkey -noout | openssl pkcs8 -topk8 -nocrypt -out "$ETC/secrets/vapid.pem"
  fi
  # B1 chạy bằng người dùng b1 trong container: chỉ tài khoản đó đọc được bí mật
  chown -R "$uid" "$ETC/secrets" /srv/b1/records /var/lib/b1
  chmod 700 "$ETC/secrets" && find "$ETC/secrets" -type f -exec chmod 600 {} +
  chmod 711 "$ETC"
  chown 70:70 /mnt/b1-backup   # postgres trong ảnh alpine
  chown -R 1883:1883 "$ETC/mqtt"   # mosquitto trong ảnh eclipse-mosquitto
}

render_keycloak() {
  local d s; d=$(envget B1_DOMAIN); s=$(cat "$ETC/secrets/uss_client_secret")
  for r in b1 utm; do
    sed -e "s|__B1_DOMAIN__|$d|g" -e "s|__B1_USS_SECRET__|$s|g" "$VPS/keycloak/realm-$r.json.template" > "$ETC/keycloak/realm-$r.json"
  done
  chmod 644 "$ETC/keycloak"/*.json; chmod 755 "$ETC/keycloak"
}

# ---------------------------------------------------------------- Keycloak
kc() { docker exec b1-keycloak /opt/keycloak/bin/kcadm.sh "$@"; }
kc_login() {
  kc config credentials --server http://localhost:8080/idp --realm master --user kcadmin \
    --password "$(envget B1_KEYCLOAK_ADMIN_PASSWORD)" >/dev/null
}
kc_wait() {
  log "chờ Keycloak"
  for _ in $(seq 1 120); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' b1-keycloak 2>/dev/null)" = healthy ] && return 0; sleep 3
  done
  die "Keycloak không lên: docker logs b1-keycloak"
}
kc_scope() {  # kc_scope <realm> <tên phạm vi>
  kc get client-scopes -r "$1" --fields name | grep -q "\"$2\"" && return 0
  kc create client-scopes -r "$1" -s name="$2" -s protocol=openid-connect \
    -s 'attributes."include.in.token.scope"=true' -s 'attributes."display.on.consent.screen"=false' >/dev/null
}
kc_client_id() { kc get clients -r "$1" -q clientId="$2" --fields id | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d[0]["id"] if d else "")'; }
kc_scope_id() { kc get client-scopes -r "$1" --fields id,name | python3 -c "import json,sys;print([x['id'] for x in json.load(sys.stdin) if x['name']=='$2'][0])"; }
kc_optional() {  # kc_optional <realm> <client> <phạm vi>...
  local r=$1 c; c=$(kc_client_id "$1" "$2"); shift 2
  for s in "$@"; do kc update "clients/$c/optional-client-scopes/$(kc_scope_id "$r" "$s")" -r "$r" >/dev/null; done
}
kc_audience() {  # kc_audience <realm> <client> <audience>
  local c; c=$(kc_client_id "$1" "$2")
  kc get "clients/$c/protocol-mappers/models" -r "$1" --fields name | grep -q "\"aud $3\"" && return 0
  kc create "clients/$c/protocol-mappers/models" -r "$1" -s "name=aud $3" -s protocol=openid-connect \
    -s protocolMapper=oidc-audience-mapper -s "config.\"included.custom.audience\"=$3" \
    -s 'config."access.token.claim"=true' -s 'config."id.token.claim"=false' >/dev/null
}
kc_service_client() {  # kc_service_client <realm> <clientId> <tên> → in secret
  local r=$1 id=$2 c
  c=$(kc_client_id "$r" "$id")
  if [ -z "$c" ]; then
    kc create clients -r "$r" -s clientId="$id" -s name="$3" -s publicClient=false -s serviceAccountsEnabled=true \
      -s standardFlowEnabled=false -s directAccessGrantsEnabled=false -s secret="$(rand 40)" >/dev/null
    c=$(kc_client_id "$r" "$id")
  fi
  kc get "clients/$c/client-secret" -r "$r" | python3 -c 'import json,sys;print(json.load(sys.stdin)["value"])'
}
kc_sa_subject() { local c; c=$(kc_client_id "$1" "$2"); kc get "clients/$c/service-account-user" -r "$1" | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])'; }

kc_setup() {
  kc_wait; kc_login
  log "Keycloak: phạm vi quyền telemetry, UTM; tắt bảng quản trị ra ngoài"
  kc_scope b1 "telemetry:write"
  for s in utm.strategic_coordination utm.conformance_monitoring_sa utm.constraint_management utm.constraint_processing \
           utm.availability_arbitration rid.service_provider rid.display_provider; do kc_scope utm "$s"; done
  kc_optional utm b1-uss utm.strategic_coordination utm.conformance_monitoring_sa utm.availability_arbitration \
    rid.service_provider rid.display_provider
  # B1 nhận biết đăng nhập có OTP qua claim amr: gắn giá trị tham chiếu cho bước mật khẩu (pwd) và bước OTP (otp).
  # Keycloak coi thiếu default.reference.maxAge là 0 (amr chỉ đúng trong giây đăng nhập), nên đặt bằng thời hạn phiên SSO.
  # Chạy lại được: execution đã có cấu hình thì cập nhật.
  local amr_age=36000
  kc get authentication/flows/browser/executions -r b1 | python3 -c '
import json,sys
for e in json.load(sys.stdin):
    ref={"auth-username-password-form":"pwd","auth-otp-form":"otp"}.get(e.get("providerId"))
    if ref: print(e["id"], ref, e.get("authenticationConfig") or "-")' | while read -r ex ref cfg; do
    if [ "$cfg" = "-" ]; then
      kc create "authentication/executions/$ex/config" -r b1 -s "alias=amr-$ref" \
        -s "config.\"default.reference.value\"=$ref" -s "config.\"default.reference.maxAge\"=$amr_age" >/dev/null
    else
      kc update "authentication/config/$cfg" -r b1 \
        -s "config.\"default.reference.value\"=$ref" -s "config.\"default.reference.maxAge\"=$amr_age" >/dev/null
    fi
  done
  local kid
  kid=$(kc get keys -r utm | python3 -c 'import json,sys;print([k["kid"] for k in json.load(sys.stdin)["keys"] if k.get("algorithm")=="RS256" and k.get("use")=="SIG"][0])')
  envset B1_UTM_JWKS_KID "$kid"
}

b1admin() { docker exec b1-api python -m b1.admin "$@"; }

# ---------------------------------------------------------------- WireGuard (MAVLink, quản trị)
wg_setup() {
  [ -f /etc/wireguard/wg0.conf ] && return 0
  log "WireGuard wg0 $WG_NET.1/24, UDP 51820 (MAVLink của khách chỉ đi trong đường hầm này)"
  umask 077
  local k; k=$(wg genkey)
  cat > /etc/wireguard/wg0.conf <<EOF
[Interface]
Address = $WG_NET.1/24
ListenPort = 51820
PrivateKey = $k
EOF
  umask 022
  systemctl enable --now wg-quick@wg0 >/dev/null
}
wg_peer() {
  local name=$1 n pub priv ip
  [ -f /etc/wireguard/wg0.conf ] || die "chưa có wg0: chạy install trước"
  if grep -q "^# peer $name\$" /etc/wireguard/wg0.conf; then die "đã có peer $name"; fi
  n=$(grep -c '^\[Peer\]' /etc/wireguard/wg0.conf || true); ip="$WG_NET.$((n + 10))"
  priv=$(wg genkey); pub=$(echo "$priv" | wg pubkey)
  printf '\n# peer %s\n[Peer]\nPublicKey = %s\nAllowedIPs = %s/32\n' "$name" "$pub" "$ip" >> /etc/wireguard/wg0.conf
  wg syncconf wg0 <(wg-quick strip wg0)
  local f="$OUT/wg-$name.conf"
  umask 077
  cat > "$f" <<EOF
[Interface]
PrivateKey = $priv
Address = $ip/32

[Peer]
PublicKey = $(wg show wg0 public-key)
Endpoint = $(envget B1_DOMAIN):51820
AllowedIPs = $WG_NET.1/32
PersistentKeepalive = 25
EOF
  umask 022
  log "cấu hình WireGuard: $f (MAVLink gửi tới udp://$WG_NET.1:14560)"
  command -v qrencode >/dev/null && qrencode -t ansiutf8 < "$f" || true
}

firewall() {
  log "tường lửa: 22, 80, 443, 8443, 9443, 8883, UDP 51820"
  ufw --force reset >/dev/null
  ufw default deny incoming >/dev/null; ufw default allow outgoing >/dev/null
  for p in 22/tcp 80/tcp 443/tcp 8443/tcp 9443/tcp 8883/tcp 51820/udp; do ufw allow "$p" >/dev/null; done
  ufw --force enable >/dev/null
  # Docker tự mở cổng đã khai báo; các cổng nội bộ (CSDL, Keycloak 8180, MAVLink) chỉ gắn vào 127.0.0.1 hoặc wg0
}

# ---------------------------------------------------------------- lệnh
cmd_install() {
  need_root
  local domain="" email="" mode=letsencrypt skip_pkg=0 nobuild=0
  while [ $# -gt 0 ]; do case $1 in
    --domain) domain=$2; shift 2;; --email) email=$2; shift 2;; --self-signed) mode=self-signed; shift;;
    --skip-packages) skip_pkg=1; shift;; --no-build) nobuild=1; shift;; *) die "tham số lạ $1";; esac; done
  [ -n "$domain" ] || die "thiếu --domain"
  [ "$mode" = self-signed ] || [ -n "$email" ] || die "Let's Encrypt cần --email"
  [ $skip_pkg = 1 ] || install_packages
  init_env "$domain" "$mode" "$email"
  [ $skip_pkg = 0 ] || envset B1_WG_ADDR 127.0.0.1   # máy thử không có WireGuard: MAVLink chỉ nghe máy cục bộ
  if [ $nobuild = 0 ]; then
    log "dựng ảnh b1-api từ $REPO"
    docker build -q -t "b1-api:$(envget B1_VERSION)" "$REPO" >/dev/null
  fi
  pki_init
  tls_setup
  signing_key
  render_keycloak
  [ $skip_pkg = 1 ] || { wg_setup; firewall; }
  log "chạy CSDL, Keycloak, cổng vào"
  compose up -d db keycloak ingress mosquitto
  kc_setup
  monitoring_setup
  log "chạy toàn bộ"
  compose up -d
  install_cron
  cmd_status
  log "xong. Tạo tài khoản quản trị: sudo $0 admin-user <tên đăng nhập> \"Họ tên\""
}

# ---------------------------------------------------------------- giám sát (Prometheus, Alertmanager, Grafana)
monitoring_setup() {
  local m="$ETC/monitoring"
  install -d -m 755 "$m"
  [ -n "$(envget B1_GRAFANA_ADMIN_PASSWORD)" ] || envset B1_GRAFANA_ADMIN_PASSWORD "$(rand)"
  # Prometheus và Alertmanager chạy với uid 65534 (nobody)
  (umask 077; printf '%s' "$(envget B1_METRICS_TOKEN)" > "$m/b1-metrics.token")
  [ -f "$m/alertmanager.yml" ] || cp "$REPO/deploy/monitoring/alertmanager.yml" "$m/alertmanager.yml"
  [ -f "$m/smtp.pass" ] || : > "$m/smtp.pass"
  chown 65534:65534 "$m/b1-metrics.token" "$m/smtp.pass" "$m/alertmanager.yml"
  chmod 600 "$m/b1-metrics.token" "$m/smtp.pass"; chmod 644 "$m/alertmanager.yml"
}

install_cron() {
  install -d -m 755 /var/lib/node-exporter-textfile /var/log/b1
  cat > /etc/cron.d/b1-vps <<EOF
# Gia hạn chứng chỉ Let's Encrypt (certbot tự chạy deploy hook), đóng mốc nhật ký truy vết hằng tháng
17 3 * * * root [ -d /etc/letsencrypt/live ] && certbot renew -q --webroot -w /var/www/certbot --deploy-hook "$VPS/b1ctl.sh tls-deploy"
0 6 1 * * root docker exec b1-api python -m b1.admin audit-anchor >> /var/log/b1/audit-anchor.log 2>&1
# Kỳ xếp lịch 16:00 giờ Việt Nam (09:00 UTC), thứ 2–6, kể cả ngày lễ
0 9 * * 1-5 root $VPS/b1ctl.sh scheduling-run >> /var/log/b1/scheduling.log 2>&1
EOF
  # cron chạy theo múi giờ của máy: giờ trên chỉ đúng khi máy để UTC
  [ "$(date +%z)" = "+0000" ] || sed -i 's/^0 9 \* \* 1-5 /0 16 * * 1-5 /' /etc/cron.d/b1-vps
  [ "$(date +%z)" = "+0000" ] || [ "$(date +%z)" = "+0700" ] || log "CẢNH BÁO: máy không để UTC hay +07:00; sửa giờ kỳ xếp lịch trong /etc/cron.d/b1-vps"
}

# Chạy kỳ xếp lịch (cron gọi lúc 16:00 thứ 2–6). Ghi kết quả cho node-exporter để Prometheus cảnh báo khi lỗi hoặc không chạy.
cmd_scheduling_run() {
  need_root
  local tf=/var/lib/node-exporter-textfile rc=0
  install -d -m 755 "$tf"
  echo "$(date -u +%FT%TZ) kỳ xếp lịch"
  docker exec -e TZ=Asia/Ho_Chi_Minh b1-api python -m b1.scheduling.cron || rc=$?
  {
    echo "# HELP b1_scheduling_cron_last_run_timestamp_seconds Lần cuối cron gọi kỳ xếp lịch"
    echo "# TYPE b1_scheduling_cron_last_run_timestamp_seconds gauge"
    echo "b1_scheduling_cron_last_run_timestamp_seconds $(date +%s)"
    echo "# HELP b1_scheduling_cron_last_exit_code Mã thoát của lần chạy cuối (0 là được)"
    echo "# TYPE b1_scheduling_cron_last_exit_code gauge"
    echo "b1_scheduling_cron_last_exit_code $rc"
  } > "$tf/b1_scheduling.prom.$$" && mv "$tf/b1_scheduling.prom.$$" "$tf/b1_scheduling.prom"
  return $rc
}

# session long|default: phiên đăng nhập 30 ngày, giữ qua lúc đóng trình duyệt (thử nghiệm), hoặc trả về mặc định
# (để yên 30 phút hay quá 10 giờ là phải đăng nhập lại). Keycloak chỉ đặt được cho cả realm, không riêng từng người.
cmd_session() {
  need_root
  local idle max persist
  case ${1:-} in
    long) idle=2592000; max=2592000; persist=true;;
    default) idle=1800; max=36000; persist=false;;
    *) die "session long|default";;
  esac
  kc_login
  kc update realms/b1 -s ssoSessionIdleTimeout=$idle -s ssoSessionMaxLifespan=$max -s rememberMe=$persist \
    -s ssoSessionIdleTimeoutRememberMe=$([ $persist = true ] && echo $idle || echo 0) \
    -s ssoSessionMaxLifespanRememberMe=$([ $persist = true ] && echo $max || echo 0) >/dev/null
  if [ $persist = true ]; then envset B1_UI_PERSIST_SESSION true; else sed -i '/^B1_UI_PERSIST_SESSION=/d' "$ENVF"; fi
  compose up -d api
  log "phiên đăng nhập: $1 (để yên tối đa ${idle}s, tối đa ${max}s)"
}

cmd_admin_user() {
  need_root
  local user=$1 name=$2 pw sub issuer
  kc_login
  if ! kc get users -r b1 -q username="$user" --fields id | grep -q '"id"'; then
    kc create users -r b1 -s username="$user" -s enabled=true -s 'requiredActions=["CONFIGURE_TOTP","UPDATE_PASSWORD"]' >/dev/null
    pw=$(rand 16)
    kc set-password -r b1 --username "$user" --new-password "$pw" --temporary
    log "mật khẩu tạm của $user: $pw (đổi và cài mã OTP ở lần đăng nhập đầu)"
  fi
  sub=$(kc get users -r b1 -q username="$user" --fields id | python3 -c 'import json,sys;print(json.load(sys.stdin)[0]["id"])')
  issuer="https://$(envget B1_DOMAIN)/idp/realms/b1"
  b1admin bootstrap --issuer "$issuer" --subject "$sub" --name "$name" || true
  log "đăng nhập: https://$(envget B1_DOMAIN)/ops/ ; tài khoản có vai trò Kỹ sư CNTT, cấp vai trò khác trong B1"
}

# ---------------------------------------------------------------- tài khoản người dùng (vai trò bất kỳ), bộ tài khoản thử
kc_user() {  # kc_user <tên đăng nhập> <mật khẩu|""> : tạo người dùng realm b1 nếu chưa có, in sub
  local user=$1 pw=$2
  if ! kc get users -r b1 -q username="$user" -q exact=true --fields id | grep -q '"id"'; then
    local ra='["CONFIGURE_TOTP"]'   # MFA bật: cài OTP ở lần đăng nhập đầu; `mfa off`: không bắt cài
    case "$(envget B1_MFA_AMR_VALUES)" in *pwd*) ra='[]';; esac
    kc create users -r b1 -s username="$user" -s enabled=true -s "requiredActions=$ra" >/dev/null 2>&1
    [ -z "$pw" ] || kc set-password -r b1 --username "$user" --new-password "$pw" >/dev/null 2>&1
  fi
  kc get users -r b1 -q username="$user" -q exact=true --fields id | python3 -c 'import json,sys;print(json.load(sys.stdin)[0]["id"])'
}

cmd_user() {  # user <tên đăng nhập> "Họ tên" --role r [--role r2] [--org "Tên đơn vị" [--org-kind k] [--customer-profile operator|training]]
  need_root
  local user=$1 name=$2; shift 2
  local args=() pw sub
  while [ $# -gt 0 ]; do case $1 in
    --role) args+=(--role "$2"); shift 2;; --org) args+=(--org-name "$2"); shift 2;;
    --org-kind) args+=(--org-kind "$2"); shift 2;; --customer-profile) args+=(--customer-profile "$2"); shift 2;;
    *) die "tham số lạ $1";; esac; done
  kc_login 2>/dev/null
  pw=""
  kc get users -r b1 -q username="$user" -q exact=true --fields id | grep -q '"id"' || pw=$(rand 14)
  sub=$(kc_user "$user" "$pw")
  b1admin user --issuer "https://$(envget B1_DOMAIN)/idp/realms/b1" --subject "$sub" --name "$name" "${args[@]}" >/dev/null
  [ -z "$pw" ] || { printf '%s\t%s\t%s\n' "$user" "$pw" "$name" >> "$OUT/users.tsv"; chmod 600 "$OUT/users.tsv"; }
  if [ -n "$pw" ]; then log "$user: tạo mới, mật khẩu $pw"; else log "$user: đã có, chỉ thêm vai trò còn thiếu"; fi
}

cmd_test_users() {  # bộ tài khoản thử, mỗi vai trò một người; mật khẩu ghi vào $OUT/users.tsv
  need_root
  local hl="Ban quản lý hành lang Tây Ninh (thử)"
  cmd_user tp.hanhlang "Trưởng bộ phận hành lang (thử)" --role corridor_head --org "$hl" --org-kind corridor
  cmd_user cb.antoan "Cán bộ an toàn bay trực ban (thử)" --role duty_safety_officer --org "$hl" --org-kind corridor
  cmd_user ks.vtm "Kỹ sư vô tuyến và mạng (thử)" --role radio_network_engineer --org "$hl" --org-kind corridor
  cmd_user ks.cntt "Kỹ sư công nghệ thông tin (thử)" --role it_engineer --org "$hl" --org-kind corridor
  cmd_user ktv.baythu "Kỹ thuật viên bay thử (thử)" --role flight_test_technician --org "$hl" --org-kind corridor
  cmd_user dp.tamthap "Điều phối bay tầm thấp (thử)" --role low_altitude_coordination --org "Bộ phận điều phối bay tầm thấp (thử)" --org-kind regulator
  cmd_user qp.giamsat "Cán bộ Bộ Quốc phòng (thử)" --role regulator --org "Bộ Quốc phòng (thử)" --org-kind regulator
  cmd_user ca.giamsat "Cán bộ Bộ Công an (thử)" --role regulator --org "Bộ Công an (thử)" --org-kind regulator
  cmd_user kt.kiemtoan "Kiểm toán viên (thử)" --role auditor --org "Đơn vị kiểm toán (thử)" --org-kind auditor
  cmd_user kh.khaithac "Nhà khai thác bay A (thử)" --role customer_operator --org "Công ty bay thử A" --customer-profile operator
  cmd_user kh.khaithac2 "Nhà khai thác bay B (thử)" --role customer_operator --org "Công ty bay thử B" --customer-profile operator
  cmd_user kh.daotao "Trường đào tạo bay C (thử)" --role customer_training --org "Trường đào tạo bay C" --customer-profile training
  log "mật khẩu: $OUT/users.tsv (chỉ root đọc). Đăng nhập: https://$(envget B1_DOMAIN)/ops/ (cán bộ), /portal/ (khách)"
}

cmd_station() {
  need_root
  local sid=$1 n cid secret sub dir d
  [[ $sid =~ ^RIS-[1-5]$ ]] || die "mã trạm phải là RIS-1 … RIS-5"
  n=${sid#RIS-}; cid="ris-$n"; d=$(envget B1_DOMAIN); dir="$OUT/$sid"
  install -d -m 700 "$dir"
  cert_issue station-ca "$dir" station "$sid" client
  kc_login
  secret=$(kc_service_client b1 "$cid" "Trạm $sid")
  kc_audience b1 "$cid" b1-api
  local c; c=$(kc_client_id b1 "$cid")
  kc get "clients/$c/protocol-mappers/models" -r b1 --fields name | grep -q '"station_id"' || \
    kc create "clients/$c/protocol-mappers/models" -r b1 -s name=station_id -s protocol=openid-connect \
      -s protocolMapper=oidc-hardcoded-claim-mapper -s config.\"claim.name\"=station_id -s "config.\"claim.value\"=$sid" \
      -s 'config."jsonType.label"=String' -s 'config."access.token.claim"=true' >/dev/null
  sub=$(kc_sa_subject b1 "$cid")
  b1admin machine-account --issuer "https://$d/idp/realms/b1" --subject "$sub" --name "Trạm $sid" --role ris_station || true
  printf '%s\n' "$secret" > "$dir/client-secret"; chmod 600 "$dir/client-secret"
  server_ca > "$dir/ca.pem"
  sed -e "s|^id = .*|id = \"$sid\"|" -e "s|^url = \"https://b1.hanhlang.local:9443\"|url = \"https://$d:9443\"|" \
      -e "s|^url = \"https://idp.hanhlang.local/realms/b1/protocol/openid-connect/token\"|url = \"https://$d/idp/realms/b1/protocol/openid-connect/token\"\nca = \"/etc/b1-edge/ca.pem\"|" \
      -e "s|^client_id = .*|client_id = \"$cid\"|" -e "s|^ip = .*|ip = \"$(getent ahostsv4 "$d" | awk 'NR==1{print $1}')\"|" \
      "$REPO/edge/station.example.toml" > "$dir/station.toml"
  tar -C "$OUT" -czf "$OUT/$sid.tar.gz" "$sid"
  log "gói cho máy trạm: $OUT/$sid.tar.gz (chép sang máy trạm, giải nén vào /etc/b1-edge, xem edge/README hoặc docs/field-test-ris.md)"
}
server_ca() {  # CA để máy khách kiểm chứng chỉ máy chủ 443/8443/9443
  if [ "$(envget B1_TLS_MODE)" = self-signed ]; then cat "$PKI/server-ca.pem"; else cat /etc/ssl/certs/ca-certificates.crt; fi
}

cmd_customer() {
  need_root
  local name=$1; shift; local org="" dir d secret sub
  while [ $# -gt 0 ]; do case $1 in --org) org=$2; shift 2;; *) die "tham số lạ $1";; esac; done
  [[ $name =~ ^[a-z0-9-]{3,40}$ ]] || die "tên khách: chữ thường, số, gạch ngang"
  d=$(envget B1_DOMAIN); dir="$OUT/customer-$name"; install -d -m 700 "$dir"
  cert_issue customer-ca "$dir" client "$name" client
  server_ca > "$dir/ca.pem"; cp "$PKI/server-ca.pem" "$dir/mqtt-ca.pem"
  if ! grep -q "^user $name\$" "$ETC/mqtt/acl"; then
    # Giai đoạn thử: khách đăng được lên chủ đề của mọi chuyến; B1 vẫn kiểm chuyến, UAS ID, trạng thái (mục O5 còn mở)
    printf '\nuser %s\ntopic write b1/v1/telemetry/+\ntopic read b1/v1/commands/+\ntopic write b1/v1/commands/+/ack\n' "$name" >> "$ETC/mqtt/acl"
    docker kill -s HUP b1-mosquitto >/dev/null 2>&1 || true
  fi
  if [ -n "$org" ]; then
    kc_login
    secret=$(kc_service_client b1 "tm-$name" "Telemetry của $name")
    kc_audience b1 "tm-$name" b1-api
    kc_optional b1 "tm-$name" "telemetry:write"
    sub=$(kc_sa_subject b1 "tm-$name")
    b1admin machine-account --issuer "https://$d/idp/realms/b1" --subject "$sub" --name "Thiết bị telemetry $name" \
      --role customer_operator --org "$org" || true
    printf 'token_url=https://%s/idp/realms/b1/protocol/openid-connect/token\nclient_id=tm-%s\nclient_secret=%s\nscope=telemetry:write\n' \
      "$d" "$name" "$secret" > "$dir/oauth.env"
    chmod 600 "$dir/oauth.env"
  fi
  cat > "$dir/README.txt" <<EOF
Kênh telemetry I-07 của khách $name tới B1 $d
- HTTPS: https://$d:8443/telemetry/v1/... chứng chỉ client.pem/client.key, kiểm máy chủ bằng ca.pem, token theo oauth.env
- MQTT 5: mqtts://$d:8883 chứng chỉ client.pem/client.key, kiểm máy chủ bằng mqtt-ca.pem
- MAVLink v2: qua WireGuard (sudo b1ctl.sh wg-peer <tên>), gửi tới udp://$WG_NET.1:14560
EOF
  tar -C "$OUT" -czf "$OUT/customer-$name.tar.gz" "customer-$name"
  log "gói cho khách: $OUT/customer-$name.tar.gz"
}

cmd_uss_client() {
  need_root
  local id=$1 host=$2 secret d; d=$(envget B1_DOMAIN)
  kc_login
  secret=$(kc_service_client utm "$id" "USS $host")
  kc_optional utm "$id" utm.strategic_coordination utm.conformance_monitoring_sa utm.availability_arbitration \
    rid.service_provider rid.display_provider
  kc_audience utm "$id" "dss.$d"; kc_audience utm "$id" "$d"
  kc_audience utm b1-uss "$host"   # B1 gọi được USS này
  log "USS $id: token https://$d/idp/realms/utm/protocol/openid-connect/token, client_id $id, secret $secret, DSS https://dss.$d"
}

cmd_backup_setup() {  # --repo s3:… --key-id … --secret-file …  |  --local (tạm: chỉ kho cục bộ, chưa có bản ngoài máy)
  need_root
  local repo="" kid="" sfile="" local_only=0
  while [ $# -gt 0 ]; do case $1 in --repo) repo=$2; shift 2;; --key-id) kid=$2; shift 2;; --secret-file) sfile=$2; shift 2;;
    --local) local_only=1; shift;; *) die "tham số lạ $1";; esac; done
  if [ $local_only = 0 ]; then
    [ -n "$repo" ] && [ -n "$kid" ] && [ -f "$sfile" ] || die "cần --repo s3:https://… --key-id … --secret-file tệp-chứa-secret (hoặc --local)"
    command -v restic >/dev/null || die "chưa có restic (apt install restic)"
  fi
  [ -f "$ETC/restic.pass" ] || (umask 077; rand 40 > "$ETC/restic.pass")
  umask 077
  cat > "$ETC/backup.env" <<EOF
B1_BACKUP_STATUS_FILE=/var/lib/b1/backup-status.json
B1_BACKUP_DIR=/mnt/b1-backup
B1_BACKUP_DIR_DB=/backup
B1_PG_EXEC="docker exec -u postgres b1-db"
B1_PG_USER=b1
B1_RECORDS_DIR=/srv/b1/records
EOF
  if [ $local_only = 0 ]; then
    cat >> "$ETC/backup.env" <<EOF
B1_RESTIC_REPO=$repo
RESTIC_PASSWORD_FILE=$ETC/restic.pass
AWS_ACCESS_KEY_ID=$kid
AWS_SECRET_ACCESS_KEY=$(cat "$sfile")
EOF
  fi
  umask 022
  set -a; . "$ETC/backup.env"; set +a
  python3 "$REPO/deploy/backup/b1_backup.py" init || true
  sed -e "s|/opt/b1/deploy/backup/b1_backup.py|python3 $REPO/deploy/backup/b1_backup.py|" -E -e 's/^((\S+\s+){5})b1 /\1root /' \
      -e "s|/etc/b1/backup.env|$ETC/backup.env|g" "$REPO/deploy/backup/b1-backup.cron" > /etc/cron.d/b1-backup
  if [ $local_only = 1 ]; then
    # Chỉ kho cục bộ trên cùng ổ: bản đầy đủ mỗi ngày, giữ 2 chuỗi, nên WAL chỉ còn khoảng 2 ngày (không đầy đĩa)
    sed -i -e 's/^15 1 \* \* 0 /15 1 * * * /' -e '/db --type incr/d' /etc/cron.d/b1-backup
  fi
  python3 "$REPO/deploy/backup/b1_backup.py" db --type full
  python3 "$REPO/deploy/backup/b1_backup.py" prune || true
  if [ $local_only = 1 ]; then
    log "sao lưu CHỈ CỤC BỘ (chưa có bản ngoài máy): mất VPS là mất dữ liệu. Chạy lại với --repo khi có kho S3"
  else
    log "sao lưu đã chạy lần đầu; lịch ở /etc/cron.d/b1-backup. Giữ một bản $ETC/restic.pass ngoài máy chủ"
  fi
}

# ---------------------------------------------------------------- tạm tắt / bật lại OTP
cmd_mfa() {  # mfa off|on: giữ nguyên mã OTP người dùng đã cài
  need_root
  local req
  case ${1:-} in
    off) envset B1_MFA_AMR_VALUES '["pwd","mfa","otp","hwk","swk"]'; req=DISABLED;;
    on) sed -i '/^B1_MFA_AMR_VALUES=/d' "$ENVF"; req=CONDITIONAL;;
    *) die "mfa off|on";;
  esac
  kc_login
  kc get authentication/flows/browser/executions -r b1 | python3 -c '
import json,sys
for e in json.load(sys.stdin):
    if e.get("authenticationFlow") and any(k in e.get("displayName", "") for k in ("2FA", "OTP")): print(e["id"])' | while read -r ex; do
    kc update authentication/flows/browser/executions -r b1 -b "{\"id\":\"$ex\",\"requirement\":\"$req\"}" >/dev/null
  done
  if [ "$1" = off ]; then
    kc get users -r b1 --fields id,requiredActions -l 1000 | python3 -c '
import json,sys
for u in json.load(sys.stdin):
    if "CONFIGURE_TOTP" in u.get("requiredActions", []):
        print(u["id"], json.dumps([a for a in u["requiredActions"] if a != "CONFIGURE_TOTP"]))' | while read -r id ra; do
      kc update "users/$id" -r b1 -s "requiredActions=$ra" >/dev/null
    done
  fi
  kc update authentication/required-actions/CONFIGURE_TOTP -r b1 -s "defaultAction=$([ "$1" = on ] && echo true || echo false)" >/dev/null
  compose up -d api
  log "MFA $1 (bước OTP của Keycloak: $req)"
}

cmd_status() {
  compose ps --format 'table {{.Name}}\t{{.Status}}'
  local d; d=$(envget B1_DOMAIN)
  docker exec b1-api python -m b1.admin security-check || true
  curl -s --cacert "$ETC/secrets/ca-bundle.pem" --resolve "$d:443:127.0.0.1" "https://$d/readyz" && echo
  curl -s --cacert "$ETC/secrets/ca-bundle.pem" --resolve "dss.$d:443:127.0.0.1" "https://dss.$d/healthy" && echo
}

cmd_update() {
  need_root
  if [ -d "$REPO/.git" ]; then git -C "$REPO" pull --ff-only
  else log "$REPO không phải bản git: dùng mã đang có (chép bản mới vào đây trước khi update)"; fi
  docker build -q -t "b1-api:$(envget B1_VERSION)" "$REPO" >/dev/null
  signing_key      # tạo khoá còn thiếu (VAPID với bản cài cũ), giữ khoá đã có
  monitoring_setup
  install_cron
  local conf; conf=$(sha256sum "$REPO/deploy/backup/postgresql-backup.conf" | cut -c1-64)
  compose up -d
  # postgresql-backup.conf gắn vào container theo tệp: thay mã nguồn thì phải khởi động lại CSDL mới đọc bản mới
  if [ -f "$ETC/.pg-backup-conf.sha" ] && [ "$(cat "$ETC/.pg-backup-conf.sha")" != "$conf" ]; then
    log "cấu hình lưu trữ WAL đổi: khởi động lại b1-db"
    compose restart db
  fi
  echo "$conf" > "$ETC/.pg-backup-conf.sha"
}

case ${1:-} in
  install) shift; cmd_install "$@";;
  admin-user) [ $# -eq 3 ] || die "admin-user <tên đăng nhập> \"Họ tên\""; cmd_admin_user "$2" "$3";;
  station) [ $# -eq 2 ] || die "station RIS-n"; cmd_station "$2";;
  customer) [ $# -ge 2 ] || die "customer <tên> [--org <mã tổ chức>]"; shift; cmd_customer "$@";;
  wg-peer) [ $# -eq 2 ] || die "wg-peer <tên>"; need_root; wg_peer "$2";;
  uss-client) [ $# -eq 3 ] || die "uss-client <client_id> <tên máy USS>"; cmd_uss_client "$2" "$3";;
  backup-setup) shift; cmd_backup_setup "$@";;
  tls-deploy) tls_deploy;;
  status) cmd_status;;
  up) compose up -d;;
  down) compose down;;
  logs) shift; compose logs -f --tail 200 "$@";;
  update) cmd_update;;
  mfa) cmd_mfa "${2:-}";;
  session) cmd_session "${2:-}";;
  user) [ $# -ge 5 ] || die "user <tên đăng nhập> \"Họ tên\" --role <vai trò> [--org \"Tên đơn vị\"]"; shift; cmd_user "$@";;
  test-users) cmd_test_users;;
  scheduling-run) cmd_scheduling_run;;
  *) sed -n '2,15p' "$0"; exit 1;;
esac
