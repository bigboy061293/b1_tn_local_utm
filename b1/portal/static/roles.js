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
