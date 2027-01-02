"""Cấu hình B1, đọc từ biến môi trường tiền tố B1_ (ví dụ B1_DATABASE_URL)."""
from __future__ import annotations

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="B1_")

    database_url: str = "postgresql+psycopg://b1:b1@localhost:5432/b1"

    # Bên cấp danh tính OIDC (Keycloak, hoặc I-08 của tỉnh): đổi bằng cấu hình, không sửa mã.
    oidc_issuer: str = "https://idp.b1.local/realms/b1"
    oidc_audience: str = "b1-api"
    jwks_url: str | None = None   # lấy khoá công khai từ bên cấp danh tính
    jwks_file: str | None = None  # hoặc tệp JWKS cục bộ (phát triển, kiểm thử)

    # Cổng khách hàng (trình duyệt) đăng nhập theo OIDC Authorization Code + PKCE với client công khai này.
    portal_client_id: str = "b1-portal"
    # Bản đồ vệ tinh (bay khu vực ngoài hành lang): lớp ảnh vệ tinh và lớp địa giới, địa danh phủ lên trên. Mặc định dùng dịch vụ
    # ảnh công khai của Esri (cần ghi nguồn; dùng thật cần kiểm điều khoản hoặc thay bằng máy chủ ảnh của tỉnh). Để trống lớp
    # địa giới thì chỉ hiện ảnh vệ tinh. Nguồn ảnh được thêm vào CSP img-src.
    map_satellite_url: str = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
    map_boundaries_url: str = ("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/"
                               "MapServer/tile/{z}/{y}/{x}")
    map_attribution: str = "Ảnh vệ tinh, địa giới: Esri, Maxar, Earthstar Geographics và cộng đồng GIS"

    # Xác thực đa yếu tố: bên cấp danh tính ghi phương thức vào claim `amr` (RFC 8176).
    mfa_amr_values: list[str] = ["mfa", "otp", "hwk", "swk"]
    # Mọi truy cập từ xa phải có MFA (Đặc tả Mục 1.1). Bật khi B1 mở ra ngoài mạng vận hành.
    require_mfa_all: bool = False
    # Trang web giữ phiên đăng nhập qua lúc đóng trình duyệt (localStorage thay cho sessionStorage của thẻ).
    # Chỉ để thử nghiệm: ai dùng lại máy đó là vào được đến khi phiên ở bên cấp danh tính hết hạn.
    ui_persist_session: bool = False
    # Ứng dụng tự tạo lược đồ khi khởi động (phát triển). Vận hành: đặt false, chủ sở hữu chạy `python -m b1.admin db-setup`.
    db_manage_schema: bool = True

    area_scope: str = "corridor-tn"

    # Mô-đun kết nối I-02 (đăng ký phương tiện của Bộ Công an): mock | manual.
    i02_connector: str = "mock"
    i02_mock_file: str | None = None

    # Dữ liệu hành lang (GeoJSON sinh bởi tools/gen_corridor.py) nạp vào dịch vụ vùng trời khi khởi động.
    corridor_dir: str = "config/corridor"
    # Khoá ký của B1 (ES256, PEM) cho bản ghi cho phép cất cánh và webhook. Chưa có thì tạo mới (chỉ dùng khi phát triển).
    signing_key_file: str = ".dev/b1_signing_key.pem"
    # Thông báo đẩy (Web Push, cài B1 như ứng dụng): khoá VAPID (EC P-256, PEM). Chưa có thì tạo mới khi không phải production;
    # production thiếu tệp thì tắt thông báo đẩy. vapid_subject là địa chỉ liên hệ gửi kèm cho dịch vụ đẩy của trình duyệt.
    vapid_key_file: str = ".dev/b1_vapid.pem"
    vapid_subject: str = "mailto:admin@b1.local"
    # Ký điện tử khi cho phép cất cánh: người ký phải đăng nhập lại trong khoảng này (claim auth_time).
    signature_max_auth_age_s: int = 600
    # Chu kỳ luồng sự kiện vùng trời đọc CSDL (giây).
    airspace_poll_s: float = 0.25
    # Vai trò chỉ được cho phép cất cánh khi có ca trực đang hiệu lực (Đặc tả Mục 1.1: Trưởng bộ phận "khi trực").
    duty_required_roles: list[str] = ["corridor_head"]

    # ---------- Bước 4: telemetry, trạm, giám sát tuân thủ ----------
    # Token gửi telemetry phải có phạm vi telemetry:write (I-07).
    telemetry_require_scope: bool = True
    # Mẫu có giờ nguồn sớm hơn giờ B1 quá chừng này (giây) bị loại: đồng hồ nguồn chưa đồng bộ.
    telemetry_max_future_s: float = 5.0
    # Gửi bù (/backfill) tính hạn mức riêng từng chuyến: tốc độ (mẫu/giây) và dung lượng xô.
    # Vượt thì trả 429 kèm Retry-After, để gửi bù hay tải dồn không chiếm đường của mẫu thời gian thực.
    backfill_rate_per_s: float = 200.0
    backfill_burst: float = 600.0
    # Hạ cánh: disarmed liên tục chừng này giây (theo giờ nguồn).
    landed_after_disarm_s: float = 10.0
    # Mất telemetry khi đang bay (giây) và chu kỳ kiểm định kỳ.
    telemetry_stale_s: float = 2.0
    monitor_tick_s: float = 0.5
    # Ranh khối, trần đọc lại từ dịch vụ vùng trời sau chừng này giây.
    monitor_context_ttl_s: float = 1.0
    # D6 (demo): nửa bề rộng vùng bình thường và vùng dự phòng tính từ tim tuyến.
    normal_half_width_m: float = 500.0
    contingency_half_width_m: float = 750.0
    battery_warn_pct: float = 25.0
    battery_crit_pct: float = 15.0
    # Độ cao địa hình một giá trị cho cả hành lang và độ cao geoid (EGM) dùng để đổi hệ quy chiếu, chờ mô hình số độ cao.
    terrain_elev_m: float = 25.0
    geoid_undulation_m: float = 0.0
    # Trục thời gian: nội suy khi hai mẫu kẹp cách nhau không quá chừng này (giây).
    timeline_max_interp_gap_s: float = 1.0
    # Gộp vết ADS-B, vết cũ (Đặc tả Mục 4.5).
    adsb_fusion_window_ms: float = 200.0
    track_stale_s: float = 15.0
    track_drop_s: float = 30.0
    # Đối chiếu Remote ID với telemetry.
    rid_mismatch_m: float = 100.0
    rid_match_max_dt_s: float = 1.0
    # Giao thông có người lái gần chuyến đang bay.
    traffic_horizontal_m: float = 2000.0
    traffic_vertical_m: float = 300.0
    # Trạm mất bản tin trạng thái quá chừng này (giây) là mất trạm (L2).
    station_timeout_s: float = 5.0
    # Mục 8.4: trạm phải áp chính sách cắt giảm trong chừng này giây kể từ khi mức suy giảm đổi, quá thì cảnh báo STATION_POLICY.
    degradation_policy_grace_s: float = 30.0
    # Luồng cảnh báo, bản đồ đọc hộp thư đi mỗi chừng này giây.
    alert_poll_s: float = 0.1
    # Kênh MAVLink v2 UDP và MQTT 5 (để trống thì không mở).
    mavlink_udp_port: int | None = None
    # Nghe mọi giao diện: cổng UDP chỉ mở trong vùng mạng trung gian nhận telemetry (Mục 8.3).
    mavlink_udp_host: str = "0.0.0.0"  # nosec B104
    mqtt_url: str | None = None
    mqtt_ca_file: str | None = None
    mqtt_cert_file: str | None = None
    mqtt_key_file: str | None = None
    # ---------- Bước 5: lệnh tới phương tiện, thang dừng, nhiệm vụ, báo cáo sự cố ----------
    # Lệnh hết hạn sau chừng này giây; gửi lại (MQTT, MAVLink) mỗi chừng này giây tới khi được xác nhận.
    command_ttl_s: float = 600.0
    command_resend_s: float = 1.0
    # Ngưỡng cam kết đang đề xuất (AT-02, chờ phương án an toàn): xác nhận ≤ 5 giây, thấy thi hành ≤ 30 giây; quá thì cảnh báo.
    command_ack_timeout_s: float = 5.0
    command_exec_timeout_s: float = 30.0
    # Vượt rào địa lý (AT-07): cảnh báo trước khi còn chừng này mét tới ranh; khi vượt, B1 tự gửi lệnh này nếu phương tiện
    # chưa tự quay về, hạ cánh (để trống thì chỉ cảnh báo). Không gửi lại cho cùng chuyến trong chừng này giây.
    geofence_warn_m: float = 200.0
    geofence_auto_action: str | None = "LAND"
    geofence_command_cooldown_s: float = 60.0
    # Nhiệm vụ an ninh – quốc phòng: yêu cầu bị huỷ được quyền đặt lại tới hết nhiệm vụ cộng chừng này ngày.
    mission_rebook_days: int = 7
    # Báo cáo sự cố: phải ký trong chừng này giây kể từ sự cố (F-09: 05–10 phút); nhắc trước hạn chừng này giây.
    incident_sign_due_s: float = 600.0
    incident_remind_before_s: float = 120.0
    # ---------- Bước 7: an ninh thông tin (Mục 8.3) ----------
    # "production": B1 không khởi động khi còn mục kiểm an ninh mức nghiêm trọng (xem `python -m b1.admin security-check`),
    # không tự tạo khoá ký, và gửi tiêu đề HSTS. "dev": chỉ ghi cảnh báo.
    deployment: Literal["dev", "production"] = "dev"
    # Địa chỉ cổng vào TLS được tin để gắn tiêu đề X-B1-TLS-*, X-B1-Client-* (CT-6). Yêu cầu từ nơi khác bị bỏ các tiêu đề đó.
    trusted_proxies: list[str] = ["127.0.0.1", "::1"]
    # ---------- Bước 7: giám sát vận hành ----------
    # Token Prometheus dùng để đọc /metrics; để trống thì chỉ máy cục bộ đọc được.
    metrics_token: str | None = None
    # ---------- Bước 7: sao lưu (Mục 8.2) ----------
    # Tệp tình trạng do deploy/backup/b1-backup.sh ghi; để trống (máy phát triển) thì chỉ xét lưu trữ WAL.
    backup_status_file: str | None = None
    backup_wal_max_age_s: float = 900.0      # mất dữ liệu tối đa của CSDL vận hành ≤15 phút
    backup_base_max_age_s: float = 26 * 3600.0  # bản sao vi sai hằng ngày
    backup_files_max_age_s: float = 900.0    # kho gói hồ sơ ≤15 phút
    backup_check_every_s: float = 60.0
    # ---------- Bước 6: hồ sơ chuyến bay, phát lại, báo cáo ----------
    # Kho gói hồ sơ (ghi một lần): "file" thư mục cục bộ, "pg" bảng chỉ ghi thêm trong CSDL; kho đối tượng khi chốt D2 (AT-13).
    records_store: str = "file"
    records_dir: str = ".dev/records"
    # Tự lập gói hồ sơ khi chuyến đã hạ cánh và không có mẫu mới trong chừng này giây (để kịp nhận mẫu gửi bù).
    records_auto: bool = True
    records_settle_s: float = 60.0
    # Báo cáo kết quả bay thử: hạn ký sau hạ cánh tính theo ngày làm việc (thứ Hai–thứ Sáu, chưa trừ ngày lễ). Mục 8.1:
    # 3 ngày năm thứ nhất, 2 ngày từ năm thứ hai.
    report_due_working_days: int = 3
    # Thời hạn lưu theo nhóm dữ liệu (F-11, Mục 7.2), số ngày; None là chưa chốt (UBND tỉnh quyết), không xoá gì của nhóm đó.
    # Nhật ký kiểm toán luôn giữ tối thiểu 5 năm (F-12). Gói hồ sơ, báo cáo đã ký không tự xoá.
    retention_days_personal: int | None = None
    retention_days_technical: int | None = None
    retention_days_security: int | None = None
    retention_auto: bool = False
    retention_interval_s: float = 3600.0
    # USS hành lang (ASTM F3548-21): gửi ý định bay của chuyến B1 lên DSS InterUSS. Tắt mặc định.
    uss_enabled: bool = False
    dss_url: str = "http://localhost:8001"
    dss_audience: str | None = None        # mặc định: tên máy trong dss_url
    uss_base_url: str = "http://localhost:8000"  # địa chỉ USS của B1 mà USS khác gọi tới
    uss_auth_kind: Literal["oauth2", "dummy"] = "oauth2"
    uss_token_url: str = "http://localhost:8085/token"
    uss_client_id: str = "b1"
    uss_client_secret_file: str | None = None
    uss_inset_m: float = 50.0              # co đa giác khối vào trong để hai khối liền nhau không chồng nhau
    uss_priority: int = 0
    uss_sync_s: float = 5.0
    uss_horizon_h: float = 72.0            # chỉ gửi chuyến bắt đầu trong khoảng này
    uss_off_nominal_radius_m: float = 300.0  # vùng ngoài kế hoạch quanh tàu bay khi Nonconforming, Contingent
    # Kiểm token USS khác gọi API USS của B1 (khoá công khai của máy chủ cấp quyền hệ sinh thái UTM)
    uss_jwks_url: str | None = None
    uss_public_key_file: str | None = None
    uss_token_issuer: str | None = None    # None: không kiểm iss
    uss_audiences: list[str] | None = None  # mặc định: tên máy trong uss_base_url
    rid_isa_horizon_min: float = 30.0      # ISA của chuyến kéo dài ít nhất tới bây giờ + chừng này phút
    rid_min_interval_s: float = 0.2        # giữ tối đa 5 điểm Remote ID mỗi giây từ telemetry
    rid_timestamp_accuracy_s: float = 0.1  # độ chính xác nhãn thời gian telemetry khai cho F3411
    uss_test_interface: bool = False       # giao diện kiểm thử InterUSS flight_planning/v1 (chỉ môi trường thử)
    # Chạy vòng kiểm định kỳ trong tiến trình API (tắt khi chạy tiến trình giám sát riêng).
    monitor_background: bool = True
