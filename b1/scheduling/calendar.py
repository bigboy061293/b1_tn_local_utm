"""Lịch khai thác: khung bay, ngày làm việc, thông số xếp lịch (Đặc tả B1 v0.1, Mục 4.3, 2.3)."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Ho_Chi_Minh")


@dataclass
class Params:
    """Giá trị ban đầu, hiệu chỉnh ở kỳ đánh giá 6 tháng. Lưu đè trong bảng scheduling.param."""
    slot_starts: list[str] = field(default_factory=lambda: ["06:00", "08:30", "13:30", "16:00"])  # [đề xuất] 4 khung 2 giờ
    slot_hours: float = 2.0
    booking_window_days: int = 60
    max_request_days: int = 5             # độ dài tối đa một yêu cầu: 5 ngày liên tục
    provisional_hold_workdays: int = 3    # hồ sơ chưa đủ: số tạm, giữ số thứ tự (không giữ khung) 3 ngày làm việc
    scheduling_deadline_workdays: int = 3  # xếp lịch ≤3 ngày làm việc từ khi hồ sơ đầy đủ
    final_confirmation_workdays: int = 3  # xác nhận lần cuối T − 3 ngày làm việc
    run_time: str = "16:00"               # kỳ xếp lịch
    open_blocks: list[str] = field(default_factory=lambda: ["block-1"])  # 6 tháng đầu chỉ Khối 1 (Mục 2.3)
    max_concurrent_corridor: int = 2      # tối đa 2 chuyến đồng thời trên toàn hành lang
    max_flights_per_block: int = 1        # mỗi khối tối đa 1 chuyến bay ngoài tầm nhìn; bản này áp cho mọi chuyến
    rebook_right_days: int = 14
    # Số khung tối đa một khách hàng giữ trên một khối hành lang trong một tuần (thứ Hai đến Chủ nhật), gộp mọi yêu cầu đang chờ
    # và đã xếp. Không khách nào được giữ cả tuần (Vu chốt 2026-12-28); Trưởng bộ phận chỉnh theo số khách tham gia. Khởi điểm 40%
    # của 20 khung.
    max_slots_per_customer_week: int = 8
    holidays: list[str] = field(default_factory=list)  # ngày nghỉ lễ YYYY-MM-DD: không tính vào hạn theo ngày làm việc, kỳ xếp lịch vẫn chạy
    # Bay khu vực ngoài hành lang (b1.area) [đề xuất, chốt trong phương án an toàn và kỳ đánh giá 6 tháng]
    area_enabled: bool = True
    area_hours: list[str] = field(default_factory=lambda: ["06:00", "18:00"])  # giờ khai thác trong ngày, giờ Việt Nam
    area_min_minutes: int = 15            # khung giờ tự khai: ngắn nhất
    area_max_hours: float = 4.0           # dài nhất
    area_max_km2: float = 25.0            # diện tích tối đa một vùng
    area_max_span_km: float = 10.0        # kích thước lớn nhất (khoảng cách xa nhất giữa hai đỉnh)
    area_max_vertices: int = 100
    area_min_radius_m: float = 50.0       # vùng khai bằng tâm + bán kính
    area_floor_min_m: float = 0.0         # sàn, so với mặt đất
    area_ceiling_max_m: float = 150.0     # trần, so với mặt đất (theo tầng khai thác hành lang đang dùng, D3 chưa chốt)
    area_min_layer_m: float = 10.0        # trần cao hơn sàn ít nhất
    area_separation_m: float = 300.0      # tách biệt ngang giữa hai vùng bay cùng giờ
    area_vertical_sep_m: float = 30.0     # hoặc tách biệt đứng giữa hai tầng
    area_max_concurrent: int = 2          # số chuyến khu vực đồng thời (riêng, không tính vào 2 chuyến của hành lang)

    @classmethod
    def from_overrides(cls, overrides: dict) -> "Params":
        p = cls()
        for k, v in overrides.items():
            if hasattr(p, k):
                setattr(p, k, v)
        return p


def is_workday(d: dt.date, p: Params) -> bool:
    return d.weekday() < 5 and d.isoformat() not in p.holidays


def is_run_day(d: dt.date) -> bool:
    """Kỳ xếp lịch tự động chạy thứ Hai đến thứ Sáu, kể cả ngày nghỉ lễ (Vu chốt 2026-12-29)."""
    return d.weekday() < 5


def add_workdays(start: dt.datetime, n: int, p: Params) -> dt.datetime:
    """Cộng n ngày làm việc (giữ giờ trong ngày, theo giờ Việt Nam)."""
    t = start.astimezone(TZ)
    while n > 0:
        t += dt.timedelta(days=1)
        if is_workday(t.date(), p):
            n -= 1
    return t


def sub_workdays(day: dt.date, n: int, p: Params) -> dt.date:
    d = day
    while n > 0:
        d -= dt.timedelta(days=1)
        if is_workday(d, p):
            n -= 1
    return d


def slot_window(day: dt.date, slot: int, p: Params) -> tuple[dt.datetime, dt.datetime]:
    hh, mm = (int(x) for x in p.slot_starts[slot].split(":"))
    start = dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=TZ)
    return start.astimezone(dt.timezone.utc), (start + dt.timedelta(hours=p.slot_hours)).astimezone(dt.timezone.utc)


def next_run_day(now: dt.datetime, p: Params) -> dt.date:
    """Ngày của kỳ xếp lịch tự động kế tiếp: hôm nay nếu có kỳ và chưa tới giờ chốt, không thì ngày có kỳ kế tiếp."""
    t = now.astimezone(TZ)
    hh, mm = (int(x) for x in p.run_time.split(":"))
    d = t.date()
    if is_run_day(d) and (t.hour, t.minute) < (hh, mm):
        return d
    d += dt.timedelta(days=1)
    while not is_run_day(d):
        d += dt.timedelta(days=1)
    return d


def last_run_before(day: dt.date, p: Params) -> dt.datetime:
    """Kỳ xếp lịch tự động cuối cùng còn xếp được khung của ngày `day`: run_time của ngày có kỳ gần nhất trước đó."""
    d = day - dt.timedelta(days=1)
    while not is_run_day(d):
        d -= dt.timedelta(days=1)
    hh, mm = (int(x) for x in p.run_time.split(":"))
    return dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ)


def week_of(day: dt.date) -> dt.date:
    """Thứ Hai của tuần chứa `day`."""
    return day - dt.timedelta(days=day.weekday())


def param_problem(key: str, value, p: Params) -> str | None:
    """Kiểm giá trị các thông số sửa được trên màn hình; None khi hợp lệ."""
    if key == "max_slots_per_customer_week":
        most = 5 * len(p.slot_starts) - 1  # nhỏ hơn số khung một tuần làm việc: không ai giữ được cả tuần
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= most:
            return f"số khung tối đa mỗi khách mỗi tuần phải là số nguyên từ 1 đến {most}"
    if key == "holidays":
        try:
            ok = isinstance(value, list) and all(dt.date.fromisoformat(x).isoformat() == x for x in value)
        except (TypeError, ValueError):
            ok = False
        if not ok:
            return "danh sách ngày nghỉ phải là các ngày dạng YYYY-MM-DD"
    return None


def earliest_schedulable_day(now: dt.datetime, p: Params) -> dt.date:
    """Ngày bay sớm nhất còn được kỳ xếp lịch tự động xếp. Kỳ xếp lịch chỉ xếp khung từ ngày hôm sau, và chỉ chạy lúc
    run_time thứ Hai đến thứ Sáu, nên khung trước ngày này sẽ thành SLOT_PASSED nếu không ai chạy kỳ xếp lịch bằng tay."""
    return next_run_day(now, p) + dt.timedelta(days=1)
