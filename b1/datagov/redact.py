"""Làm mờ thông tin cá nhân trong gói hồ sơ khi trích xuất (F-11 "tự động làm mờ", Mục 7.2).

Thay giá trị của các trường cá nhân bằng bí danh `ẩn-<8 ký tự>` (HMAC-SHA256 với khoá của B1 và mã lần trích xuất): cùng một
người trong một lần trích xuất có cùng bí danh (đọc được diễn biến), giữa hai lần trích xuất thì không nối được. Vị trí người
điều khiển bị bỏ hẳn. Vai trò (actor_roles) giữ lại.
"""
from __future__ import annotations

import hashlib
import hmac

from b1.datagov.catalog import PERSONAL_KEYS

DROP = frozenset({"operatorPosition", "operator_position", "source_ip", "narrative"})


class Redactor:
    def __init__(self, key: bytes, scope: str):
        self.key, self.scope, self.count = key, scope.encode(), 0

    def alias(self, v) -> str:
        return "ẩn-" + hmac.new(self.key, self.scope + b"|" + str(v).encode(), hashlib.sha256).hexdigest()[:8]

    def __call__(self, obj, parent_key: str | None = None):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k in PERSONAL_KEYS and v not in (None, "", [], {}):
                    # "subject" của cảnh báo là UAS ID, trạm: chỉ làm mờ "subject" trong khối người ký
                    if k == "subject" and parent_key not in ("signer", "actor"):
                        out[k] = self(v, k)
                        continue
                    if isinstance(v, str) and v.startswith("system"):  # tác nhân là B1, không phải người
                        out[k] = v
                        continue
                    self.count += 1
                    if k in DROP:
                        continue
                    out[k] = self.alias(v) if not isinstance(v, (dict, list)) else "ẩn"
                else:
                    out[k] = self(v, k)
            return out
        if isinstance(obj, list):
            return [self(x, parent_key) for x in obj]
        return obj
