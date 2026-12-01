"""Kho gói hồ sơ, ghi một lần. Dịch vụ hồ sơ chỉ dùng put/get/exists nên thay kho (thư mục, kho đối tượng có khoá
đối tượng WORM) không phải sửa lớp xử lý (AT-13)."""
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


def make(kind: str, root: str) -> RecordStore:
    if kind == "file":
        return FileStore(root)
    raise ValueError(f"kho hồ sơ không hỗ trợ: {kind}")
