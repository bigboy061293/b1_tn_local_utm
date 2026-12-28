"""Cổng khách hàng (lớp L7): trang tĩnh, đăng nhập OIDC Authorization Code + PKCE ngay trên trình duyệt, gọi API B1."""
from __future__ import annotations

import pathlib

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, RedirectResponse

STATIC = pathlib.Path(__file__).resolve().parent / "static"
router = APIRouter(include_in_schema=False)


@router.get("/")
def home() -> FileResponse:
    """Trang chủ: người dùng chọn vai trò khách hàng hoặc người quản lý rồi mới đăng nhập."""
    return FileResponse(STATIC / "home.html", headers={"Cache-Control": "no-store"})


@router.get("/portal")
def portal_redirect() -> RedirectResponse:
    return RedirectResponse("/portal/")


@router.get("/portal/")
def portal_index() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@router.get("/ops")
def ops_redirect() -> RedirectResponse:
    return RedirectResponse("/ops/")


@router.get("/ops/")
def ops_index() -> FileResponse:
    """Trang vận hành cho cán bộ: bản đồ trạng thái khối, kế hoạch kích hoạt, gói dữ liệu, hiệp đồng (F-03)."""
    return FileResponse(STATIC / "ops.html", headers={"Cache-Control": "no-store"})


@router.get("/ops/registry")
def ops_registry() -> FileResponse:
    """Duyệt hồ sơ (F-01): Trưởng bộ phận xác nhận giấy tờ, thiết bị, lập hồ sơ khách hàng, xem yêu cầu bay còn thiếu gì;
    Kỹ thuật viên bay thử ghi kết quả CT-1…8."""
    return FileResponse(STATIC / "registry.html", headers={"Cache-Control": "no-store"})


@router.get("/ops/live")
def ops_live() -> FileResponse:
    """Bản đồ trực tiếp (F-05, F-06): chuyến đang bay, vết ADS-B và Remote ID, trạng thái trạm, cảnh báo."""
    return FileResponse(STATIC / "live.html", headers={"Cache-Control": "no-store"})


@router.get("/ops/area")
def ops_area() -> FileResponse:
    """Bay khu vực ngoài hành lang trên bản đồ vệ tinh: vùng đã xếp lịch, chuyến đang bay và toạ độ hiện tại."""
    return FileResponse(STATIC / "area-ops.html", headers={"Cache-Control": "no-store"})


@router.get("/ops/replay")
def ops_replay() -> FileResponse:
    """Phát lại một chuyến từ gói hồ sơ niêm phong (F-10)."""
    return FileResponse(STATIC / "replay.html", headers={"Cache-Control": "no-store"})


@router.get("/ops/reports")
def ops_reports() -> FileResponse:
    """Báo cáo kết quả bay thử: xem, viết, ký (F-10)."""
    return FileResponse(STATIC / "reports.html", headers={"Cache-Control": "no-store"})


@router.get("/portal/register")
def portal_register() -> FileResponse:
    """Xin cấp tài khoản B1 sau khi đã đăng nhập ở bên cấp danh tính (F-12). Dùng cho cả khách hàng và cán bộ."""
    return FileResponse(STATIC / "register.html", headers={"Cache-Control": "no-store"})


@router.get("/ops/accounts")
def ops_accounts() -> FileResponse:
    """Kỹ sư công nghệ thông tin duyệt yêu cầu cấp tài khoản và rà soát tài khoản (F-12)."""
    return FileResponse(STATIC / "accounts.html", headers={"Cache-Control": "no-store"})


@router.get("/portal/config.json")
def portal_config(request: Request) -> dict:
    s = request.app.state.settings
    return {"issuer": s.oidc_issuer, "client_id": s.portal_client_id, "api": "",
            "require_mfa": s.require_mfa_all, "mfa_amr": s.mfa_amr_values,
            "map": {"satellite": s.map_satellite_url, "boundaries": s.map_boundaries_url, "attribution": s.map_attribution}}
