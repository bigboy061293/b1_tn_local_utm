"""Cầu MQTT 5 → I-07 (kênh ưu tiên 2). B1 đăng ký `b1/v1/telemetry/+` trên hệ thống truyền bản tin (D2), QoS 1.

Tải là một `TelemetrySample` hoặc `{"samples": [...]}` dạng JSON. Máy chủ MQTT xác thực khách bằng chứng chỉ hai chiều
và chỉ cho mỗi khách đăng lên chủ đề chuyến của mình (ACL); B1 vẫn kiểm lại lược đồ, chuyến, UAS ID, trạng thái chuyến như
kênh HTTPS. Thư viện paho-mqtt (EPL-2.0 / EDL-1.0).
"""
from __future__ import annotations

import json
import logging
import ssl
import urllib.parse
import uuid

log = logging.getLogger("b1.mqtt")
TOPIC = "b1/v1/telemetry/+"
# Lệnh xuống (bước 5): B1 đăng b1/v1/commands/{flightId}, trạm điều khiển của khách xác nhận lên …/{flightId}/ack.
COMMAND_TOPIC = "b1/v1/commands/{}"
ACK_TOPIC = "b1/v1/commands/+/ack"


def tls_context(ca_file: str | None, cert_file: str | None, key_file: str | None) -> ssl.SSLContext:
    """TLS 1.3 trở lên (Mục 8.3), kiểm chứng chỉ và tên máy chủ MQTT; chứng chỉ khách của B1 nếu máy chủ đòi."""
    ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=ca_file)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    if cert_file:
        ctx.load_cert_chain(cert_file, key_file)
    return ctx


class MqttBridge:
    def __init__(self, telemetry, url: str, client_id: str = "b1-telemetry-bridge", ca_file: str | None = None,
                 cert_file: str | None = None, key_file: str | None = None):
        import paho.mqtt.client as mqtt

        self.telemetry = telemetry
        u = urllib.parse.urlparse(url)  # mqtt://host:1883 hoặc mqtts://host:8883
        self.host, self.port = u.hostname or "localhost", u.port or (8883 if u.scheme == "mqtts" else 1883)
        self.stats = {"messages": 0, "samples": 0, "rejected": 0, "errors": 0}
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, protocol=mqtt.MQTTv5)
        if u.username:
            self.client.username_pw_set(urllib.parse.unquote(u.username), urllib.parse.unquote(u.password or ""))
        if u.scheme == "mqtts":
            self.client.tls_set_context(tls_context(ca_file, cert_file, key_file))
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.connected = False
        self.on_command_ack = None  # callable(command_id, flight_id, result, detail), do dịch vụ lệnh gắn vào
        self.flights: set[uuid.UUID] = set()  # chuyến đã gửi telemetry qua MQTT: trạm điều khiển dùng kênh này, nhận lệnh ở đây

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        log.info("MQTT kết nối %s:%s (%s)", self.host, self.port, reason_code)
        client.subscribe([(TOPIC, 1), (ACK_TOPIC, 1)])
        self.connected = True

    def _on_message(self, client, userdata, msg):
        self.stats["messages"] += 1
        try:
            ack = self.handle(msg.topic, msg.payload)
            self.stats["samples"] += ack.get("accepted", 0)
            self.stats["rejected"] += len(ack.get("rejected", []))
        except Exception as e:  # noqa: BLE001
            self.stats["errors"] += 1
            log.info("MQTT %s: %s", msg.topic, e)

    def handle(self, topic: str, payload: bytes) -> dict:
        if topic.startswith("b1/v1/commands/") and topic.endswith("/ack"):
            return self.handle_ack(topic, payload)
        fid = uuid.UUID(topic.rsplit("/", 1)[-1])
        body = json.loads(payload)
        samples = body["samples"] if isinstance(body, dict) and "samples" in body else [body]
        target = self.telemetry.check_target(self.telemetry.target(fid), None, backfill=False)
        self.flights.add(fid)
        return self.telemetry.ingest(target, samples[:200], "mqtt")

    def handle_ack(self, topic: str, payload: bytes) -> dict:
        fid = uuid.UUID(topic.split("/")[3])
        body = json.loads(payload)
        if self.on_command_ack is not None:
            self.on_command_ack(uuid.UUID(body["commandId"]), fid, body.get("result", "accepted"), body.get("detail"))
        return {"accepted": 0, "rejected": []}

    def send(self, msg: dict, kind: str, flight_id: uuid.UUID) -> str | None:
        """Đăng lệnh xuống cho trạm điều khiển của khách (QoS 1). Trả None khi chưa kết nối máy chủ MQTT."""
        if not self.connected or flight_id not in self.flights:
            return None
        topic = COMMAND_TOPIC.format(flight_id)
        info = self.client.publish(topic, json.dumps(msg, ensure_ascii=False), qos=1)
        return f"{topic} mid {info.mid}"

    def start(self) -> None:
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()
