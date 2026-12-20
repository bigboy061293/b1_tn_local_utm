#!/bin/sh
# Chạy một lần khi khởi tạo CSDL (docker-entrypoint-initdb.d):
#   - b1_app: tài khoản ứng dụng B1, không phải chủ sở hữu lược đồ; quyền do `python -m b1.admin db-setup` cấp (dịch vụ db-setup)
#   - keycloak: CSDL và tài khoản riêng cho bên cấp danh tính, không đụng lược đồ của B1
set -e
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres <<SQL
CREATE ROLE b1_app LOGIN PASSWORD '${APP_DB_PASSWORD}';
GRANT CONNECT ON DATABASE b1 TO b1_app;
CREATE ROLE keycloak LOGIN PASSWORD '${KEYCLOAK_DB_PASSWORD}';
CREATE DATABASE keycloak OWNER keycloak;
SQL
