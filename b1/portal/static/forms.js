// Dùng chung cho Cổng khách hàng và trang Hồ sơ: lời nhắc ô nhập bằng tiếng Việt, chặn gửi trùng khi nhấp đúp.

const dateVi = (s) => /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10).split("-").reverse().join("/") : s;

function hint(el) {
  const v = el.validity;
  if (v.valueMissing) return el.type === "checkbox" || el.type === "radio" || el.tagName === "SELECT" ? "Chọn mục này." : "Điền ô này.";
  if (v.badInput) return "Giá trị chưa đúng, nhập lại.";
  if (v.tooShort) return `Nhập ít nhất ${el.minLength} ký tự.`;
  if (v.tooLong) return `Nhập tối đa ${el.maxLength} ký tự.`;
  if (v.rangeUnderflow) return `Giá trị nhỏ nhất là ${dateVi(el.min)}.`;
  if (v.rangeOverflow) return `Giá trị lớn nhất là ${dateVi(el.max)}.`;
  if (v.stepMismatch) return "Giá trị chưa đúng bước cho phép.";
  if (v.patternMismatch) return el.title || "Giá trị chưa đúng dạng.";
  return "";
}

/** Trình duyệt nhắc theo ngôn ngữ của máy; đổi sang tiếng Việt cho mọi ô trong trang. */
export function vietnameseHints() {
  document.addEventListener("invalid", (ev) => { ev.target.setCustomValidity(""); ev.target.setCustomValidity(hint(ev.target)); }, true);
  for (const e of ["input", "change"]) document.addEventListener(e, (ev) => ev.target.setCustomValidity?.(""), true);
  // Ô có thể đã được trang tự điền sau lần nhắc trước: kiểm lại từ đầu mỗi lần bấm gửi.
  document.addEventListener("click", (ev) => { for (const el of ev.target.closest?.("button")?.form?.elements || []) el.setCustomValidity?.(""); }, true);
}

const sent = new Map();
/** Hai lần gửi giống hệt nhau trong lúc chờ hoặc ngay sau đó (nhấp đúp) chỉ tạo một yêu cầu; nút vừa bấm bị khoá khi đang gửi. */
export function sendOnce(key, send) {
  if (sent.has(key)) return sent.get(key);
  const btn = document.activeElement?.closest?.("button"), locked = btn && !btn.disabled;
  if (locked) btn.disabled = true;
  const p = send().finally(() => { if (locked) btn.disabled = false; });
  sent.set(key, p);
  p.then(() => setTimeout(() => sent.delete(key), 1500), () => sent.delete(key));
  return p;
}

const FIELD = { full_name: "Họ tên", display_name: "Họ tên", name: "Tên", unified_id: "Mã định danh thống nhất", uas_id: "UAS ID", vn_registration_no: "Số đăng ký Việt Nam",
  model: "Mẫu", mtow_kg: "Khối lượng cất cánh tối đa", max_speed_ms: "Tốc độ lớn nhất", flight_mgmt_device_id: "Thiết bị quản lý hoạt động bay", config_ref: "Cấu hình",
  number: "Số giấy tờ", valid_from: "Hiệu lực từ", valid_to: "Hiệu lực đến", file_ref: "Tệp", note: "Lý do, ghi chú", status_note: "Lý do", reason: "Lý do", report_ref: "Số biên bản",
  tested_at: "Thời điểm thử", results: "Kết quả", priority_group: "Nhóm ưu tiên", priority_basis: "Căn cứ", block_ids: "Khối", items: "Khung bay", windows: "Giờ bay",
  starts_at: "Giờ bắt đầu", ends_at: "Giờ kết thúc", floor_m: "Sàn", ceiling_m: "Trần", radius_m: "Bán kính", center: "Tâm vùng", aircraft_id: "Phương tiện", pilot_id: "Người điều khiển",
  owner_id: "Chủ giấy tờ", email: "Thư điện tử", phone: "Điện thoại", org_id: "Đơn vị", org_note: "Đơn vị", requested_roles: "Vai trò", roles: "Vai trò", expires_at: "Ngày hết hạn" };

function fieldError(x) {
  const c = x.ctx || {}, t = x.type || "";
  if (t === "value_error" || t === "assertion_error") return x.msg.replace(/^(Value|Assertion) error, /, "").replace(/^./, (m) => m.toUpperCase());
  const what = t === "missing" || (t === "string_too_short" && c.min_length === 1) ? "chưa điền"
    : t === "string_too_short" ? `cần ít nhất ${c.min_length} ký tự` : t === "string_too_long" ? `tối đa ${c.max_length} ký tự`
    : t === "too_short" ? `cần ít nhất ${c.min_length} mục` : t === "too_long" ? `tối đa ${c.max_length} mục`
    : t === "greater_than" ? `phải lớn hơn ${c.gt}` : t === "greater_than_equal" ? `nhỏ nhất là ${c.ge}`
    : t === "less_than" ? `phải nhỏ hơn ${c.lt}` : t === "less_than_equal" ? `lớn nhất là ${c.le}` : "chưa đúng dạng";
  const name = [...(x.loc || [])].reverse().find((k) => typeof k === "string" && k !== "body");
  return `${FIELD[name] || name || "Dữ liệu"}: ${what}`;
}
/** Câu lỗi cho người dùng từ phần `detail` máy chủ trả: lỗi kiểm ô nhập đổi sang tiếng Việt, kèm tên ô. */
export function errorText(detail, status) {
  if (Array.isArray(detail)) return [...new Set(detail.map(fieldError))].join("; ");
  return detail?.message || (typeof detail === "string" && detail) || `lỗi ${status}`;
}
