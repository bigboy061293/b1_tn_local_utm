"""Hàm dùng chung cho số liệu theo kỳ (báo cáo tháng, báo cáo đột xuất, F-09). Mỗi dịch vụ tự tính trên bảng của mình qua
`period_stats(since, until)`; dịch vụ báo cáo chỉ gọi các hàm đó, không đọc thẳng bảng của dịch vụ khác (AT-13)."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session


def in_period(col, since: dt.datetime, until: dt.datetime):
    return (col >= since) & (col < until)


def count_by(s: Session, col, *where) -> dict[str, int]:
    """{giá trị: số dòng}, sắp theo giá trị."""
    rows = s.execute(select(col, func.count()).where(*where).group_by(col)).all()
    return {str(k): int(n) for k, n in sorted(rows, key=lambda r: str(r[0]))}


def seconds_stats(values: list[float]) -> dict:
    """n, trung vị, p95, lớn nhất (giây), làm tròn 0,1 s; rỗng thì chỉ n = 0."""
    xs = sorted(v for v in values if v is not None)
    if not xs:
        return {"n": 0}
    q = lambda p: xs[min(len(xs) - 1, max(0, int(round(p * (len(xs) - 1)))))]  # noqa: E731
    return {"n": len(xs), "p50_s": round(q(0.5), 1), "p95_s": round(q(0.95), 1), "max_s": round(xs[-1], 1)}
