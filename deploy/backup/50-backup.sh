#!/bin/sh
# Chạy một lần khi khởi tạo CSDL (docker-entrypoint-initdb.d): nạp cấu hình lưu trữ WAL, tạo thư mục kho cục bộ.
set -e
mkdir -p /backup/wal /backup/base
echo "include '/etc/postgresql/postgresql-backup.conf'" >> "$PGDATA/postgresql.conf"
