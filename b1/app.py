"""Ứng dụng B1 (lớp L6). Chạy: `uvicorn --factory b1.app:create_app`."""
from __future__ import annotations

import contextlib
import logging
import threading

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from b1.airspace.api import router as airspace_router
from b1.airspace.service import AirspaceService
from b1.area.api import router as area_router
from b1.area.service import AreaService
from b1.audit.api import router as audit_router
from b1.audit.service import AuditService
from b1.auth import TokenVerifier
from b1.config import Settings
from b1.control.api import i07_router as control_i07_router
from b1.control.api import router as control_router
from b1.control.commands import CommandService
from b1.control.service import ControlService
from b1.connectors import i02
from b1.backup.service import BackupMonitor
from b1.opsmon.api import HttpMetrics
from b1.opsmon.api import router as opsmon_router
from b1.opsmon.metrics import Metrics
from b1.degradation.service import DegradationService
from b1.db import init_db, make_engine, make_sessionmaker
from b1.gate import DbGate
from b1.gateway.api import router as gateway_router
from b1.identity.api import router as identity_router
from b1.identity.registration import router as registration_router
from b1.incidents.service import IncidentService
from b1.monitoring.api import router as monitoring_router
from b1.monitoring.service import MonitorService
from b1.netrid.api import device_router as netrid_device_router
from b1.netrid.api import router as netrid_router
from b1.netrid.service import NetridService
from b1.notify.api import push_router
from b1.notify.api import router as notify_router
from b1.notify.push import PushService
from b1.notify.service import NotifyService
from b1.operations.api import duty_router, weather_router
from b1.operations.api import router as operations_router
from b1.operations.service import OperationsService
from b1.portal.routes import STATIC as PORTAL_STATIC
from b1.portal.routes import router as portal_router
from b1.datagov.api import router as datagov_router
from b1.datagov.service import DataGovService
from b1.oversight.api import router as oversight_router
from b1.oversight.service import OversightService
from b1.records import storage as record_storage
from b1.records.api import router as records_router
from b1.records.reports import ReportService
from b1.records.service import RecordService
from b1.registry.api import router as registry_router
from b1.registry.service import RegistryService
from b1.scheduling.api import router as scheduling_router
from b1.scheduling.service import SchedulingService
from b1.security.headers import SecurityHeaders
from b1.security.posture import enforce as security_enforce
from b1.signing import Signer
from b1.surveillance.api import ops_router as surveillance_router
from b1.surveillance.api import router as ris_router
from b1.surveillance.service import SurveillanceService
from b1.telemetry.api import ops_router as telemetry_ops_router
from b1.telemetry.api import router as telemetry_router
from b1.telemetry.ct import CtService
from b1.telemetry.ct_api import router as ct_router
from b1.telemetry.service import TelemetryService
from b1.rid.api import inj_router as rid_inj_router
from b1.rid.api import router as rid_router
from b1.rid.service import RidService
from b1.uss.api import fp_router as uss_fp_router
from b1.uss.api import router as uss_router
from b1.uss.api import ver_router as uss_ver_router
from b1.uss.auth import EcosystemVerifier
from b1.uss.service import UssService
from b1.uss.testing import FlightPlanningTester

log = logging.getLogger("b1")

DISCLAIMERS = [
    "B1 không thay thế hệ thống quản lý bay quốc gia.",
    "B1 không phải sản phẩm tin tức hàng không, không thay AIP, NOTAM.",
    "\"Phê duyệt\" trên B1 là phê duyệt lịch bay nội bộ, không phải phép bay.",
    "Hệ thống chỉ nhận biết giao thông hợp tác, không phát hiện phương tiện bay không hợp tác.",
]


def create_app(settings: Settings | None = None, *, create_schema: bool = True) -> FastAPI:
    settings = settings or Settings()
    findings = security_enforce(settings)  # vận hành thật mà cấu hình chưa an toàn thì dừng ở đây, trước khi chạm CSDL
    engine = make_engine(settings.database_url)
    if create_schema and settings.db_manage_schema:
        init_db(engine)
    findings += security_enforce(settings, engine)  # quyền CSDL của ứng dụng trên nhật ký truy vết (AT-10)
    app = FastAPI(title="B1 Tây Ninh Local UTM", version="0.2.0-dev", lifespan=_lifespan)
    app.state.settings = settings
    app.state.security_findings = findings
    app.state.engine = engine
    app.state.sessionmaker = make_sessionmaker(engine)
    app.state.audit = AuditService(app.state.sessionmaker)
    app.state.verifier = TokenVerifier(settings)
    app.state.registry = RegistryService(app.state.sessionmaker)
    app.state.i02 = i02.make(settings.i02_connector, settings.i02_mock_file)
    app.state.operations = OperationsService(app.state.sessionmaker)
    app.state.push = PushService(app.state.sessionmaker, settings.vapid_key_file, settings.vapid_subject,
                                 create=settings.deployment != "production")
    app.state.notify = NotifyService(app.state.sessionmaker, app.state.push)
    app.state.scheduling = SchedulingService(app.state.sessionmaker, app.state.registry, app.state.operations, app.state.audit,
                                             app.state.notify)
    app.state.airspace = AirspaceService(app.state.sessionmaker, app.state.audit)
    if create_schema:
        app.state.airspace.load_config(settings.corridor_dir)
    app.state.signer = Signer(settings.signing_key_file, create=settings.deployment != "production")
    app.state.monitor = MonitorService(app.state.sessionmaker, settings, app.state.audit, app.state.airspace, app.state.operations)
    app.state.surveillance = SurveillanceService(app.state.sessionmaker, settings, app.state.monitor, app.state.airspace)
    app.state.monitor.surveillance = app.state.surveillance
    app.state.monitor.push = app.state.push
    app.state.telemetry = TelemetryService(app.state.sessionmaker, settings, app.state.operations, app.state.monitor)
    app.state.ctsessions = CtService(app.state.sessionmaker, app.state.registry, app.state.monitor, app.state.audit)
    app.state.commands = CommandService(app.state.sessionmaker, settings, app.state.signer, app.state.monitor, app.state.audit)
    app.state.control = ControlService(app.state.sessionmaker, settings, app.state.commands, app.state.operations,
                                       app.state.airspace, app.state.scheduling, app.state.monitor, app.state.audit,
                                       app.state.notify)
    app.state.incidents = IncidentService(app.state.sessionmaker, settings, app.state.control, app.state.commands,
                                          app.state.monitor, app.state.operations, app.state.signer, app.state.audit)
    app.state.records = RecordService(app.state.sessionmaker, settings, record_storage.make(settings.records_store, settings.records_dir, engine),
                                      app.state.signer, app.state.audit, operations=app.state.operations,
                                      telemetry=app.state.telemetry, monitor=app.state.monitor, commands=app.state.commands,
                                      control=app.state.control, incidents=app.state.incidents,
                                      surveillance=app.state.surveillance)
    app.state.reports = ReportService(app.state.sessionmaker, settings, app.state.records, app.state.monitor, app.state.signer,
                                      app.state.audit)
    from b1.records.period import PeriodReportService
    app.state.period_reports = PeriodReportService(
        app.state.sessionmaker, app.state.records, app.state.signer, app.state.audit,
        sources={"flights": app.state.operations, "scheduling": app.state.scheduling, "airspace": app.state.airspace,
                 "alerts": app.state.monitor, "control": app.state.control, "incidents": app.state.incidents,
                 "test_reports": app.state.reports, "audit": app.state.audit})
    app.state.netrid = NetridService(app.state.sessionmaker, app.state.signer, app.state.commands, app.state.audit)
    app.state.datagov = DataGovService(settings, records=app.state.records, reports=app.state.reports, telemetry=app.state.telemetry,
                                       surveillance=app.state.surveillance, monitor=app.state.monitor, audit=app.state.audit,
                                       signer=app.state.signer)
    app.state.oversight = OversightService(monitor=app.state.monitor, airspace=app.state.airspace, operations=app.state.operations)
    app.state.monitor.control, app.state.monitor.commands = app.state.control, app.state.commands
    app.state.monitor.periodic += [app.state.commands.tick, app.state.control.tick, app.state.incidents.tick,
                               app.state.records.tick, app.state.reports.tick, app.state.datagov.tick,
                               app.state.period_reports.tick]
    app.state.scheduling.mission_conflict = app.state.control.mission_conflict
    # Bay khu vực ngoài hành lang: thừa kế xếp lịch, vùng trời, giám sát; nhiệm vụ trên khối hành lang áp cả vùng khu vực chạm khối
    app.state.area = AreaService(app.state.sessionmaker, settings, airspace=app.state.airspace, scheduling=app.state.scheduling,
                                 audit=app.state.audit)
    app.state.area.monitor = app.state.monitor
    app.state.scheduling.area = app.state.area
    app.state.control.area_touching = app.state.area.area_blocks_touching
    from b1.monitoring.weather import WeatherService
    app.state.weather = WeatherService(settings.corridor_dir, airspace=app.state.airspace, surveillance=app.state.surveillance,
                                       registry=app.state.registry)
    app.state.scheduling.weather = app.state.weather
    app.state.degradation = DegradationService(settings, surveillance=app.state.surveillance, airspace=app.state.airspace,
                                               monitor=app.state.monitor)
    app.state.scheduling.segment_lock = app.state.degradation.segment_lock
    app.state.monitor.periodic.append(app.state.degradation.tick)
    app.state.backup = BackupMonitor(settings, engine=app.state.engine, monitor=app.state.monitor)
    app.state.monitor.periodic.append(app.state.backup.tick)
    app.state.uss = UssService(app.state.sessionmaker, settings, operations=app.state.operations, airspace=app.state.airspace,
                               audit=app.state.audit, monitor=app.state.monitor)
    app.state.uss_verifier = EcosystemVerifier(settings)
    app.state.uss_tester = FlightPlanningTester(app.state.uss)
    app.state.monitor.periodic.append(app.state.uss.tick)
    app.state.rid = RidService(app.state.sessionmaker, settings, operations=app.state.operations, airspace=app.state.airspace,
                               registry=app.state.registry, audit=app.state.audit, uss=app.state.uss, monitor=app.state.monitor)
    app.state.monitor.rid = app.state.rid
    app.state.monitor.periodic.append(app.state.rid.tick)
    app.state.metrics = Metrics(app.version)
    app.state.metrics.instrument(app)
    app.add_middleware(DbGate)
    app.add_middleware(HttpMetrics, metrics=app.state.metrics)
    app.add_middleware(SecurityHeaders, settings=settings)
    app.state.control.listeners.append(app.state.incidents.on_control)
    app.state.commands.listeners.append(app.state.incidents.on_command)
    app.include_router(identity_router)
    app.include_router(registration_router)
    app.include_router(audit_router)
    app.include_router(registry_router)
    app.include_router(scheduling_router)
    app.include_router(area_router)
    app.include_router(notify_router)
    app.include_router(push_router)
    app.include_router(gateway_router)
    app.include_router(portal_router)
    app.mount("/portal/static", StaticFiles(directory=PORTAL_STATIC), name="portal-static")
    app.include_router(operations_router)
    app.include_router(duty_router)
    app.include_router(weather_router)
    app.include_router(airspace_router)
    app.include_router(telemetry_router)
    app.include_router(telemetry_ops_router)
    app.include_router(ct_router)
    app.include_router(ris_router)
    app.include_router(surveillance_router)
    app.include_router(monitoring_router)
    app.include_router(control_router)
    app.include_router(control_i07_router)
    app.include_router(records_router)
    app.include_router(netrid_router)
    app.include_router(netrid_device_router)
    app.include_router(datagov_router)
    app.include_router(oversight_router)
    app.include_router(opsmon_router)
    app.include_router(uss_router)
    app.include_router(uss_fp_router)
    app.include_router(uss_ver_router)
    app.include_router(rid_router)
    app.include_router(rid_inj_router)

    @app.get("/v1/disclaimers", tags=["Chung"])
    def disclaimers() -> dict:
        return {"items": DISCLAIMERS}

    @app.get("/v1/signing-keys", tags=["Chung"])
    def signing_keys() -> dict:
        """Khoá công khai của B1 (JWKS) để kiểm chữ ký bản ghi cho phép cất cánh."""
        return app.state.signer.jwks()

    return app


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI):
    """Vòng kiểm định kỳ của giám sát (mất telemetry, trạm, vết cũ) và các kênh MAVLink, MQTT nếu cấu hình."""
    st = app.state.settings
    stop = threading.Event()
    extra = []
    fs = app.state.security_findings
    if fs:
        log.warning("kiểm an ninh: %d mục nghiêm trọng, %d cảnh báo (python -m b1.admin security-check)",
                    sum(f.level == "critical" for f in fs), sum(f.level == "warn" for f in fs))
    if st.monitor_background:
        def loop():
            while not stop.wait(st.monitor_tick_s):
                try:
                    app.state.monitor.tick()
                except Exception:  # noqa: BLE001
                    log.exception("vòng kiểm giám sát lỗi")
        threading.Thread(target=loop, name="b1-monitor", daemon=True).start()
    if st.mavlink_udp_port:
        from b1.telemetry.mavlink import MavlinkGateway
        app.state.mavlink = MavlinkGateway(app.state.telemetry, app.state.sessionmaker, st.mavlink_udp_host, st.mavlink_udp_port)
        app.state.mavlink.start()
        app.state.mavlink.on_command_ack = app.state.commands.ack_mavlink
        app.state.commands.attach("mavlink", app.state.mavlink)
        extra.append(app.state.mavlink)
    if st.mqtt_url:
        from b1.telemetry.mqtt import MqttBridge
        app.state.mqtt = MqttBridge(app.state.telemetry, st.mqtt_url, ca_file=st.mqtt_ca_file, cert_file=st.mqtt_cert_file,
                                    key_file=st.mqtt_key_file)
        app.state.mqtt.on_command_ack = lambda cid, fid, result, detail: app.state.commands.ack(cid, "mqtt", result, detail, flight_id=fid)
        app.state.mqtt.start()
        app.state.commands.attach("mqtt", app.state.mqtt)
        extra.append(app.state.mqtt)
    try:
        yield
    finally:
        stop.set()
        for x in extra:
            x.stop()
