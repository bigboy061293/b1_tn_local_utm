"""I-10 (chờ duyệt): đăng ký thiết bị Network Remote ID và kênh lệnh qua thiết bị. Giao thức tạm, xem b1/netrid/service.py."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from b1.auth import Principal, require
from b1.control.commands import CommandError
from b1.identity.roles import Perm
from b1.netrid.models import NetridDevice
from b1.netrid.service import PROFILES, NetridError

router = APIRouter(prefix="/v1/netrid", tags=["I-10 Network Remote ID (chờ duyệt)"])
device_router = APIRouter(prefix="/netrid/v1/devices/{device_id}", tags=["I-10 Network Remote ID (chờ duyệt)"])


def _err(e: NetridError | CommandError) -> HTTPException:
    return HTTPException(e.status, e.detail)


# ---------- quản lý thiết bị (Trưởng bộ phận) ----------

class DeviceIn(BaseModel):
    device_id: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$", description="Số sê-ri thiết bị")
    uas_id: str = Field(min_length=3, max_length=64, description="UAS ID của phương tiện gắn thiết bị")
    profile: Literal[PROFILES] = Field(description="identification: chỉ nhận dạng; guardian: giám hộ, can thiệp được bộ điều khiển bay")
    public_jwk: dict = Field(description="Khoá công khai EC P-256 (JWK) của thiết bị, dùng kiểm chữ ký yêu cầu")
    note: str | None = Field(default=None, max_length=500)


class RevokeIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/devices", status_code=201)
def register_device(body: DeviceIn, request: Request, p: Principal = Depends(require(Perm.REGISTRY_VERIFY))) -> dict:
    """Duyệt một thiết bị Network Remote ID cho UAS ID. Chỉ Trưởng bộ phận (xác thực đa yếu tố), ghi nhật ký."""
    try:
        return request.app.state.netrid.register(p.actor(), device_id=body.device_id, uas_id=body.uas_id, profile=body.profile,
                                                 public_jwk=body.public_jwk, note=body.note)
    except NetridError as e:
        raise _err(e)


@router.get("/devices")
def list_devices(request: Request, uas_id: str | None = None, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    return {"items": request.app.state.netrid.devices(uas_id)}


@router.post("/devices/{device_id}/revoke")
def revoke_device(device_id: str, body: RevokeIn, request: Request, p: Principal = Depends(require(Perm.REGISTRY_VERIFY))) -> dict:
    try:
        return request.app.state.netrid.revoke(p.actor(), device_id, body.reason)
    except NetridError as e:
        raise _err(e)


# ---------- thiết bị gọi (chữ ký thiết bị, không dùng token người dùng) ----------

async def device_auth(device_id: str, request: Request) -> NetridDevice:
    body = await request.body()
    try:
        return await run_in_threadpool(request.app.state.netrid.authenticate, device_id, request.headers.get("authorization"),
                                       request.method, request.url.path, body)
    except NetridError as e:
        raise HTTPException(e.status, e.detail, headers={"WWW-Authenticate": "Device"}) from e


class HeartbeatIn(BaseModel):
    ready: bool = Field(description="Thiết bị sẵn sàng thi hành lệnh")
    fc_link: bool | None = Field(default=None, description="Liên kết với bộ điều khiển bay (cấu hình giám hộ)")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    alt_m: float | None = None
    firmware: str | None = Field(default=None, max_length=64)


class DeviceAckIn(BaseModel):
    result: Literal["accepted", "rejected"]
    detail: str | None = Field(default=None, max_length=300)


@device_router.post("/heartbeat")
def heartbeat(body: HeartbeatIn, request: Request, d: NetridDevice = Depends(device_auth)) -> dict:
    """Nhịp tim, mỗi 1–5 giây. Thiết bị được coi là trực tuyến nếu có nhịp tim hoặc hỏi vòng trong 5 giây gần nhất."""
    return request.app.state.netrid.heartbeat(d, body.model_dump(exclude_none=True))


@device_router.get("/interventions")
def interventions(request: Request, after: int = Query(default=0, ge=0), wait: float = Query(default=0, ge=0, le=25),
                  d: NetridDevice = Depends(device_auth)) -> dict:
    """Bản tin can thiệp cho các lệnh đang mở của UAS ID gắn thiết bị, có commandSeq > `after`. `wait` > 0: hỏi vòng dài.

    Mỗi bản tin là JWS ES256 của B1 (khoá ở /v1/signing-keys), typ b1.i10.intervention, aud = mã thiết bị, seq tăng dần,
    exp 30 giây. Thiết bị kiểm chữ ký, aud, exp, seq, UAS ID rồi mới thi hành; khử trùng theo commandId."""
    return {"items": request.app.state.netrid.poll(d, after, wait)}


@device_router.post("/interventions/{command_id}/ack")
def ack(command_id: uuid.UUID, body: DeviceAckIn, request: Request, d: NetridDevice = Depends(device_auth)) -> dict:
    try:
        c = request.app.state.netrid.ack(d, command_id, body.result, body.detail)
    except (NetridError, CommandError) as e:
        raise _err(e)
    return {"commandId": c["id"], "state": c["state"], "ackedAt": c["acked_at"], "ackChannel": c["ack_channel"]}
