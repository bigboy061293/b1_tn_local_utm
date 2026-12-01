"""Kênh lệnh qua thiết bị Network Remote ID gắn trên phương tiện (I-10, chờ duyệt theo Phụ lục 07 chưa công bố).

Vũ chốt ngày 30/11/2026: lệnh dừng, hạ cánh đi qua cả kênh telemetry của khách (I-07) lẫn thiết bị Network Remote ID.
Phụ lục 07 chưa công bố nên đây là giao thức tạm của B1, gói trong một mô-đun kết nối để thay khi có giao thức chính thức
mà không sửa dịch vụ lệnh:

- Thiết bị → B1: mỗi yêu cầu mang `Authorization: Device <JWS>` ký bằng khoá riêng của thiết bị (ES256), claims sub (mã thiết
  bị), iat, jti, htm, htu (phương thức, đường dẫn), bsha (SHA-256 của thân yêu cầu). B1 từ chối chữ ký sai, thiết bị chưa duyệt
  hoặc đã thu hồi, iat lệch quá 30 giây, jti đã dùng, và yêu cầu không khớp phương thức, đường dẫn, thân.
- B1 → thiết bị: bản tin can thiệp là JWS ES256 của B1 với typ b1.i10.intervention, aud = mã thiết bị, seq tăng dần theo thiết
  bị, exp = iat + 30 giây, và nội dung lệnh (id, chuyến, UAS ID, lệnh, lý do, hạn lệnh). Thiết bị phải từ chối bản tin sai chữ
  ký, sai aud, quá exp, seq không tăng, hoặc UAS ID không phải của mình (AT-14).
- Cùng một lệnh đi song song trên I-07 và I-10; xác nhận tới trước từ kênh nào thì ghi kênh đó. Thiết bị vẫn nhận lệnh tới khi
  lệnh đóng (thi hành xong, thay, hết hạn), kể cả khi trạm của khách đã xác nhận.
- Chữ ký yêu cầu không phủ chuỗi truy vấn (chỉ `wait` của hỏi vòng dài, không ảnh hưởng an toàn).
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import threading
import time
import uuid

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from b1.audit.service import Actor
from b1.control.commands import CommandService, iso
from b1.netrid.models import NetridDevice

PROFILES = ("identification", "guardian")
SKEW_S = 30.0
ENVELOPE_TTL_S = 30.0
ONLINE_S = 5.0


class NetridError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def body_sha(body: bytes) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b"=").decode()


def device_out(d: NetridDevice) -> dict:
    online = d.last_seen_at is not None and (_now() - d.last_seen_at).total_seconds() <= ONLINE_S
    return {"id": str(d.id), "device_id": d.device_id, "uas_id": d.uas_id, "profile": d.profile, "note": d.note, "state": d.state,
            "approved_by": d.approved_by and str(d.approved_by), "approved_at": iso(d.approved_at), "revoked_at": iso(d.revoked_at),
            "last_seen_at": iso(d.last_seen_at), "online": online, "last_status": d.last_status,
            "key_thumbprint": thumbprint(d.public_jwk)}


def thumbprint(jwk: dict) -> str:
    s = json.dumps({k: jwk[k] for k in ("crv", "kty", "x", "y")}, separators=(",", ":"), sort_keys=True)
    return base64.urlsafe_b64encode(hashlib.sha256(s.encode()).digest()).rstrip(b"=").decode()


class NetridService:
    def __init__(self, sm: sessionmaker[Session], signer, commands: CommandService, audit):
        self.sm, self.signer, self.commands, self.audit = sm, signer, commands, audit
        self.lock = threading.Lock()
        self._jti: dict[str, float] = {}  # chống gửi lại trong cửa sổ 2 × SKEW_S (một tiến trình; nhiều bản chạy thì cần kho chung)

    # ---------- đăng ký, duyệt ----------

    def register(self, actor: Actor, *, device_id: str, uas_id: str, profile: str, public_jwk: dict, note: str | None) -> dict:
        if profile not in PROFILES:
            raise NetridError(400, f"cấu hình là một trong {', '.join(PROFILES)}")
        try:
            key = jwt.PyJWK({**public_jwk, "alg": "ES256"})
        except Exception as e:  # noqa: BLE001
            raise NetridError(400, f"khoá công khai không hợp lệ: {e}") from e
        if public_jwk.get("kty") != "EC" or public_jwk.get("crv") != "P-256" or "d" in public_jwk or key is None:
            raise NetridError(400, "khoá phải là EC P-256 công khai (không gửi khoá riêng)")
        jwk = {k: public_jwk[k] for k in ("kty", "crv", "x", "y")}
        with self.sm() as s:
            old = s.scalar(select(NetridDevice).where(NetridDevice.device_id == device_id))
            if old is not None and old.state == "active":
                raise NetridError(409, "thiết bị đã đăng ký; thu hồi trước khi đăng ký lại")
            if old is not None:
                s.delete(old)
                s.flush()
            d = NetridDevice(device_id=device_id, uas_id=uas_id, profile=profile, public_jwk=jwk, note=note, state="active",
                             approved_by=actor.id, approved_at=_now(), downlink_seq=0, last_status={})
            s.add(d)
            s.commit()
            out = device_out(d)
        self.audit.record(actor, "netrid.device.approve", target_type="netrid_device", target_id=out["id"], after=out)
        return out

    def revoke(self, actor: Actor, device_id: str, reason: str) -> dict:
        with self.sm() as s:
            d = s.scalar(select(NetridDevice).where(NetridDevice.device_id == device_id).with_for_update())
            if d is None:
                raise NetridError(404, "không có thiết bị")
            if d.state != "active":
                raise NetridError(409, "thiết bị đã thu hồi")
            before = device_out(d)
            d.state, d.revoked_at = "revoked", _now()
            s.commit()
            out = device_out(d)
        self.audit.record(actor, "netrid.device.revoke", target_type="netrid_device", target_id=out["id"], before=before, after=out,
                          detail={"reason": reason})
        return out

    def devices(self, uas_id: str | None = None) -> list[dict]:
        with self.sm() as s:
            q = select(NetridDevice).order_by(NetridDevice.approved_at.desc())
            if uas_id:
                q = q.where(NetridDevice.uas_id == uas_id)
            return [device_out(d) for d in s.scalars(q)]

    # ---------- xác thực yêu cầu của thiết bị ----------

    def authenticate(self, device_id: str, authorization: str | None, method: str, path: str, body: bytes) -> NetridDevice:
        if not authorization or not authorization.startswith("Device "):
            raise NetridError(401, "thiếu chữ ký thiết bị (Authorization: Device <JWS>)")
        tok = authorization[7:].strip()
        with self.sm() as s:
            d = s.scalar(select(NetridDevice).where(NetridDevice.device_id == device_id))
            if d is not None:
                s.expunge(d)
        if d is None or d.state != "active":
            raise NetridError(401, "thiết bị chưa được duyệt hoặc đã thu hồi")
        try:
            claims = jwt.decode(tok, jwt.PyJWK({**d.public_jwk, "alg": "ES256"}).key, algorithms=["ES256"],
                                options={"require": ["sub", "iat", "jti"], "verify_iat": False})
        except jwt.PyJWTError as e:
            raise NetridError(401, f"chữ ký thiết bị không hợp lệ: {e}") from e
        now = time.time()
        if claims.get("sub") != device_id:
            raise NetridError(401, "chữ ký của thiết bị khác")
        if abs(now - float(claims["iat"])) > SKEW_S:
            raise NetridError(401, f"yêu cầu cũ hoặc đồng hồ thiết bị lệch quá {SKEW_S:.0f} giây")
        if claims.get("htm") != method or claims.get("htu") != path or claims.get("bsha") != body_sha(body):
            raise NetridError(401, "chữ ký không khớp phương thức, đường dẫn hoặc thân yêu cầu")
        with self.lock:
            for k in [k for k, t in self._jti.items() if now - t > 2 * SKEW_S]:
                del self._jti[k]
            key = f"{device_id}:{claims['jti']}"
            if key in self._jti:
                raise NetridError(401, "yêu cầu gửi lại (jti đã dùng)")
            self._jti[key] = now
        return d

    def heartbeat(self, d: NetridDevice, status: dict) -> dict:
        now = _now()
        with self.sm() as s:
            x = s.get(NetridDevice, d.id, with_for_update=True)
            x.last_seen_at, x.last_status = now, {**status, "received_at": iso(now)}
            s.commit()
        return {"server_time": iso(now)}

    # ---------- bản tin can thiệp ----------

    def _envelopes(self, d: NetridDevice, rows: list[dict]) -> list[dict]:
        if not rows:
            return []
        now = _now()
        with self.sm() as s:
            x = s.get(NetridDevice, d.id, with_for_update=True)
            first = x.downlink_seq + 1
            x.downlink_seq += len(rows)
            x.last_seen_at = now
            s.commit()
        out = []
        for i, c in enumerate(rows):
            claims = {"typ": "b1.i10.intervention", "iss": "b1", "aud": d.device_id, "seq": first + i,
                      "iat": int(now.timestamp()), "exp": int(now.timestamp() + ENVELOPE_TTL_S),
                      "command": {"id": c["id"], "flight_id": c["flight_id"], "uas_id": c["uas_id"], "command": c["kind"],
                                  "reason": c["reason"], "issued_at": c["issued_at"], "expires_at": c["expires_at"]}}
            out.append({"seq": first + i, "commandSeq": c["seq"], "commandId": c["id"], "command": c["kind"],
                        "envelope": self.signer.sign(claims)})
        return out

    def poll(self, d: NetridDevice, after: int = 0, wait_s: float = 0.0) -> list[dict]:
        """Lệnh đang mở cho UAS ID của thiết bị, kể cả lệnh trạm của khách đã xác nhận (để thiết bị giám hộ vẫn thi hành nếu
        trạm xác nhận mà không làm), có số thứ tự lệnh > after (thiết bị gửi số lớn nhất đã nhận để hỏi vòng dài không quay rỗng).
        Mỗi lần trả là bản tin mới (seq mới, exp mới): thiết bị khử trùng theo commandId."""
        rows = self.commands.open_for_uas(d.uas_id, after, wait_s)
        out = self._envelopes(d, rows)
        for c, e in zip(rows, out):
            if not any(x["channel"] == "netrid" for x in c["sends"]):
                self.commands.mark_sent(uuid.UUID(c["id"]), "netrid", f"thiết bị {d.device_id} ({d.profile}) nhận bản tin seq {e['seq']}")
        return out

    def ack(self, d: NetridDevice, command_id: uuid.UUID, result: str, detail: str | None) -> dict:
        c = self.commands.get(command_id)
        if c is None or c["uas_id"] != d.uas_id:
            raise NetridError(404, "không có lệnh này cho phương tiện gắn thiết bị")
        out = self.commands.ack(command_id, "netrid", result, detail, flight_id=uuid.UUID(c["flight_id"]))
        if out.get("ack_channel") != "netrid":  # kênh khác xác nhận trước: vẫn ghi lại là thiết bị đã nhận
            self.commands.mark_sent(command_id, "netrid", f"thiết bị {d.device_id} xác nhận {result} (sau kênh {out.get('ack_channel')})")
        return out
