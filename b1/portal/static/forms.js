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
