"""Kho gói hồ sơ, ghi một lần. Dịch vụ hồ sơ chỉ dùng put/get/exists nên thay kho (thư mục, bảng PostgreSQL chỉ ghi
thêm, kho đối tượng có khoá đối tượng WORM) không phải sửa lớp xử lý (AT-13).

Hợp đồng chung của mọi kho:
- `put` khoá đã có thì báo `FileExistsError`, không ghi đè;
- `get` khoá chưa có thì báo `FileNotFoundError`;
- đã ghi thì không sửa, không xoá được qua kho.

Chọn kho bằng `B1_RECORDS_STORE`: `file` (mặc định, thư mục `B1_RECORDS_DIR`) hoặc `pg` (bảng `records.object_blob`).
"""
from __future__ import annotations

import os
import pathlib
from typing import Protocol


class RecordStore(Protocol):
    name: str

    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...


class FileStore:
    """Thư mục cục bộ: tạo tệp độc quyền (không ghi đè), chỉ đọc sau khi ghi."""
    name = "file"

    def __init__(self, root: str):
        self.root = pathlib.Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> pathlib.Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("khoá ngoài kho")
        return p

    def put(self, key: str, data: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


PG_DDL = """
CREATE TABLE IF NOT EXISTS records.object_blob (
  key text PRIMARY KEY CHECK (length(key) BETWEEN 1 AND 500),
  data bytea NOT NULL,
  sha256 char(64) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE OR REPLACE FUNCTION records.forbid_blob_change() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'records.object_blob chỉ được ghi thêm (%%)', TG_OP;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS object_blob_append_only ON records.object_blob;
CREATE TRIGGER object_blob_append_only BEFORE UPDATE OR DELETE ON records.object_blob
  FOR EACH ROW EXECUTE FUNCTION records.forbid_blob_change();
DROP TRIGGER IF EXISTS object_blob_no_truncate ON records.object_blob;
CREATE TRIGGER object_blob_no_truncate BEFORE TRUNCATE ON records.object_blob
  FOR EACH STATEMENT EXECUTE FUNCTION records.forbid_blob_change();
"""


class PgStore:
    """Bảng `records.object_blob` trong CSDL vận hành: chỉ ghi thêm (trigger chặn UPDATE, DELETE, TRUNCATE), đi cùng sao
    lưu PostgreSQL (bước 7b) nên không cần kho riêng. Hợp với gói hồ sơ cỡ vài chục MB; lớn hơn thì dùng kho đối tượng."""
    name = "pg"

    def __init__(self, engine):
        from sqlalchemy import text

        self.engine, self._text = engine, text
        try:
            with engine.begin() as c:
                c.exec_driver_sql(PG_DDL)
        except Exception:  # noqa: BLE001  tài khoản ứng dụng không có quyền DDL: chủ sở hữu đã tạo bảng
            with engine.connect() as c:
                c.execute(text("SELECT 1 FROM records.object_blob LIMIT 0"))

    def put(self, key: str, data: bytes) -> None:
        import hashlib

        from sqlalchemy.exc import IntegrityError

        try:
            with self.engine.begin() as c:
                c.execute(self._text("INSERT INTO records.object_blob (key, data, sha256) VALUES (:k, :d, :h)"),
                          {"k": key, "d": data, "h": hashlib.sha256(data).hexdigest()})
        except IntegrityError as e:
            raise FileExistsError(key) from e

    def get(self, key: str) -> bytes:
        with self.engine.connect() as c:
            row = c.execute(self._text("SELECT data FROM records.object_blob WHERE key = :k"), {"k": key}).first()
        if row is None:
            raise FileNotFoundError(key)
        return bytes(row[0])

    def exists(self, key: str) -> bool:
        with self.engine.connect() as c:
            return c.execute(self._text("SELECT 1 FROM records.object_blob WHERE key = :k"), {"k": key}).first() is not None


def make(kind: str, root: str, engine=None) -> RecordStore:
    if kind == "file":
        return FileStore(root)
    if kind == "pg":
        if engine is None:
            raise ValueError("kho pg cần kết nối CSDL")
        return PgStore(engine)
    raise ValueError(f"kho hồ sơ không hỗ trợ: {kind}")
