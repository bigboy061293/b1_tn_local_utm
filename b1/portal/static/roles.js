// Tên vai trò hiển thị (Đặc tả Mục 1.1). Tài khoản máy (cổng tỉnh, trạm RIS) không đăng ký qua màn hình.
export const ROLES = {
  corridor_head: ["Trưởng bộ phận quản lý hành lang", "staff"],
  duty_safety_officer: ["Cán bộ an toàn bay trực ban", "staff"],
  radio_network_engineer: ["Kỹ sư vô tuyến và mạng", "staff"],
  it_engineer: ["Kỹ sư công nghệ thông tin", "staff"],
  flight_test_technician: ["Kỹ thuật viên bay thử", "staff"],
  customer_operator: ["Khách hàng: nhà khai thác bay", "customer"],
  customer_training: ["Khách hàng: bộ phận đào tạo", "customer"],
  regulator: ["Cơ quan quản lý (Bộ Quốc phòng, Bộ Công an, Ban công tác)", "oversight"],
  low_altitude_coordination: ["Bộ phận điều phối bay tầm thấp", "oversight"],
  auditor: ["Kiểm toán", "oversight"],
};
export const MACHINE = { province_portal: "Cổng đăng ký bay tỉnh (máy)", ris_station: "Trạm RIS (máy)" };
export const roleName = (r) => ROLES[r]?.[0] || MACHINE[r] || r;
export const REG_STATUS = { pending: ["Đang chờ duyệt", "warn"], approved: ["Đã duyệt", "ok"], rejected: ["Bị từ chối", "bad"],
                            withdrawn: ["Đã rút", ""] };
export const ORG_KIND = { corridor: "Hành lang", customer: "Khách hàng", regulator: "Cơ quan quản lý", auditor: "Kiểm toán" };

// Trang vận hành theo vai trò: mỗi vai trò có trang mở đầu và 4 trang chính riêng (thanh tab điện thoại, thứ tự menu máy tính).
// Người có nhiều vai trò dùng hồ sơ của vai trò đứng trước trong danh sách này.
const STAFF_ALL = ["corridor_head", "duty_safety_officer", "radio_network_engineer", "it_engineer", "flight_test_technician",
  "regulator", "low_altitude_coordination", "auditor"];
const PROFILES = [
  ["corridor_head", "/ops/registry", ["/ops/registry", "/ops/live", "/ops/", "/ops/area"]],
  ["duty_safety_officer", "/ops/live", ["/ops/live", "/ops/", "/ops/area", "/ops/replay"]],
  ["flight_test_technician", "/ops/registry", ["/ops/registry", "/ops/live", "/ops/reports", "/ops/replay"]],
  ["it_engineer", "/ops/accounts", ["/ops/accounts", "/ops/live", "/ops/reports", "/ops/replay"]],
  ["radio_network_engineer", "/ops/live", ["/ops/live", "/ops/", "/ops/replay", "/ops/reports"]],
  ["regulator", "/ops/live", ["/ops/live", "/ops/", "/ops/replay", "/ops/reports"]],
  ["low_altitude_coordination", "/ops/live", ["/ops/live", "/ops/", "/ops/replay", "/ops/reports"]],
  ["auditor", "/ops/reports", ["/ops/reports", "/ops/replay", "/ops/live", "/ops/"]],
];
export function opsProfile(roles = []) {
  const p = PROFILES.find(([r]) => roles.includes(r));
  // Trang không dùng được thì ẩn khỏi menu: Tài khoản chỉ cho kỹ sư CNTT, Hồ sơ chỉ cho cán bộ.
  const hide = [];
  if (!roles.includes("it_engineer")) hide.push("/ops/accounts");
  if (!roles.some((r) => STAFF_ALL.includes(r))) hide.push("/ops/registry");
  return p ? { role: p[0], start: p[1], main: p[2], hide } : null;
}
// Trang vận hành gọi hàm này sau khi tải /v1/me để thanh điều hướng (nav.js) sắp xếp theo vai trò.
export function shareMe(me) {
  sessionStorage.setItem("b1.ops.me", JSON.stringify({ roles: me.roles }));
  dispatchEvent(new CustomEvent("b1:me", { detail: me }));
}
