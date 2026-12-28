import { init, login, logout, accessToken } from "./auth.js";
import { ROLES } from "./roles.js";
import { areaPage } from "./area.js";
import { errorText, sendOnce, vietnameseHints } from "./forms.js";

// ---------- tiện ích ----------
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtDate = (d) => d ? new Date(d).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric" }) : "";
const fmtTime = (d) => d ? new Date(d).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit", year: "numeric" }) : "";
const isoDay = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const addDays = (s, n) => { const d = new Date(`${s}T00:00:00`); d.setDate(d.getDate() + n); return isoDay(d); };
const blockLabel = (b) => /^block-\d+$/.test(b) ? `Khối ${b.slice(6)}` : b;  // block-1 → Khối 1; mã vùng KV-… giữ nguyên
const blocksText = (ids) => ids.map(blockLabel).join(", ");
const toast = (msg) => { const d = document.createElement("div"); d.textContent = msg; $("#toast").append(d); setTimeout(() => d.remove(), 5000); };

const DOC_KINDS = {
  registration_certificate: "Giấy chứng nhận đăng ký", temporary_registration: "Đăng ký tạm thời",
  technical_status_certificate: "Giấy xác nhận tình trạng kỹ thuật", pilot_licence: "Giấy phép người điều khiển",
  test_permit: "Giấy phép thử nghiệm", flight_permit: "Phép bay", insurance: "Bảo hiểm",
};
// Mỗi loại giấy tờ là của ai (máy chủ kiểm cùng quy tắc): ô "Của" chỉ hiện đúng đối tượng.
const DOC_GROUPS = [["Giấy tờ của phương tiện", ["registration_certificate", "temporary_registration", "technical_status_certificate"], ["aircraft"]],
  ["Giấy tờ của người điều khiển", ["pilot_licence"], ["pilot"]],
  ["Phép bay và bảo hiểm (cho cả khách hàng hoặc riêng một phương tiện)", ["test_permit", "flight_permit", "insurance"], ["customer", "aircraft"]]];
const STATUS = {
  provisional: ["Số tạm, hồ sơ chưa đủ", "warn"], queued: ["Đang chờ xếp lịch", ""], scheduled: ["Đã xếp lịch", "ok"],
  partial: ["Xếp được một phần", "warn"], not_scheduled: ["Không xếp được", "bad"], expired: ["Hết hạn bổ sung hồ sơ", "bad"],
  cancelled: ["Đã huỷ", "bad"], requested: ["Đang chờ", ""], submitted: ["Đã nộp, chờ xác nhận", "warn"],
  verified: ["Đã xác nhận", "ok"], rejected: ["Bị từ chối", "bad"],
};
const REASON = { BLOCK_TAKEN: "Khối đã xếp cho yêu cầu khác", QUOTA: "Đã đủ số khung tối đa mỗi khách trong tuần", CORRIDOR_FULL: "Hành lang đủ 2 chuyến", BLOCK_CLOSED: "Khối chưa mở",
  INELIGIBLE: "Hồ sơ chưa đủ", SLOT_PASSED: "Đã qua khung", FINAL_CHECK_FAILED: "Không qua xác nhận cuối T − 3",
  CUSTOMER_CANCELLED: "Bạn đã huỷ", HOLD_EXPIRED: "Hết hạn bổ sung hồ sơ", AMENDED: "Đã điều chỉnh, thay bằng khung mới",
  AIRSPACE_TAKEN: "Vùng trùng giờ với chuyến đã xếp", AREA_TAKEN: "Khối trùng giờ với vùng bay khu vực đã xếp",
  AIRCRAFT_BUSY: "Phương tiện đã có chuyến khác cùng giờ", PILOT_BUSY: "Người điều khiển đã có chuyến khác cùng giờ",
  AREA_FULL: "Đủ số chuyến khu vực đồng thời", REJECTED: "Trưởng bộ phận từ chối", MISSION_MODE: "Nhiệm vụ an ninh – quốc phòng", STATION_DOWN: "Mất trạm RIS" };
const RULE = { OWNERSHIP: "Phương tiện, người điều khiển không hợp lệ", REGISTRATION: "Đăng ký phương tiện",
  TECHNICAL_STATUS: "Tình trạng kỹ thuật", PILOT_LICENCE: "Giấy phép người điều khiển", FLIGHT_MGMT_DEVICE: "Thiết bị quản lý hoạt động bay",
  PERMIT: "Giấy phép thử nghiệm hoặc phép bay", CONFORMANCE: "CT-1…CT-8", INSURANCE: "Bảo hiểm",
  PERMIT_SCOPE: "Phạm vi giấy phép bay (vùng, trần, giờ)", REJECTED: "Trưởng bộ phận từ chối" };
const badge = (s) => { const [t, c] = STATUS[s] || [s, ""]; return `<span class="badge ${c}">${esc(t)}</span>`; };

async function api(path, opts = {}) {
  return (opts.method || "GET") === "GET" ? send(path, opts) : sendOnce(`${opts.method} ${path} ${JSON.stringify(opts.body ?? null)}`, () => send(path, opts));
}
async function send(path, opts) {
  const tok = await accessToken();
  if (!tok) { await login(); throw new Error("cần đăng nhập"); }
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}`, ...(opts.headers || {}) },
                                body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body });
  const data = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) {
    throw new Error(errorText(data?.detail, r.status));
  }
  return data;
}
const formData = (form) => Object.fromEntries([...new FormData(form)].filter(([, v]) => v !== ""));
// Yêu cầu đang chờ mà hồ sơ nay lại thiếu: không ghi "đang chờ xếp lịch" như thể đã đủ.
const reqBadge = (x) => x.status === "queued" && x.missing?.length ? `<span class="badge bad">Đang chờ, thiếu hồ sơ</span>` : badge(x.status);
const missingList = (missing) => `<ul>${missing.map((m) => `<li><strong>${esc(m.message)}</strong> <span class="mono">${esc(m.detail)}</span></li>`).join("")}</ul>`;

// Vị trí theo từng khung: chỉ đếm người tranh đúng khung đó, không đếm cả hàng chờ của mọi ngày.
const positions = (r) => { const ps = r.items.filter((i) => i.position); return !ps.length ? "" : ps.every((i) => i.position === 1)
  ? "Chưa có yêu cầu nào đứng trước bạn ở các khung này." : `Vị trí chờ: ${ps.map((i) => `${fmtDate(i.starts_at)} ${fmtTime(i.starts_at).split(" ")[0]} thứ ${i.position}`).join("; ")}.`; };

// ---------- dữ liệu dùng chung ----------
let me, customer, params;
async function lists() {
  const [ac, pi] = await Promise.all([api("/v1/registry/aircraft"), api("/v1/registry/pilots")]);
  return { aircraft: ac.items, usable: ac.items.filter((a) => !a.retired), pilots: pi.items };
}

// ---------- trang ----------
const pages = {
  async "/"() {
    const [n, r] = await Promise.all([api("/v1/notifications"), api("/v1/scheduling/requests")]);
    const active = r.items.filter((x) => x.active);
    // Gộp thông báo theo yêu cầu: dòng mới nhất hiện, các dòng trước xếp gọn. Số tạm cũ tính cùng số chính thức.
    const official = Object.fromEntries(r.items.filter((x) => x.temp_no).map((x) => [x.temp_no, x.queue_no]));
    const groups = new Map();
    for (const x of n.items) { const k = x.ref ? official[x.ref] || x.ref : x.id; groups.set(k, [...(groups.get(k) || []), x]); }
    const one = (x) => `<div class="notif ${x.read_at ? "read" : ""}" data-id="${x.id}">
          <div class="t">${esc(x.title)}</div><div>${esc(x.body)}</div><small>${fmtTime(x.created_at)}</small></div>`;
    // Việc khách hàng cần làm ngay: yêu cầu còn thiếu hồ sơ hoặc đang giữ chỗ tạm, đứng trước số liệu.
    const todo = active.filter((x) => x.missing?.length || x.status === "provisional");
    main.innerHTML = `<h1>Xin chào, ${esc(customer.name)}</h1>
      <div class="quick"><a class="button primary" href="#/new">Đặt lịch bay</a><a class="button" href="#/area">Bay khu vực</a>
        <a class="button" href="#/requests">Yêu cầu của tôi</a></div>
      ${todo.length ? `<div class="card todo"><h2>Cần bạn bổ sung</h2>${todo.map((x) => `<a class="todorow" href="#/requests/${x.id}">
        <span class="mono">${esc(x.queue_no)}</span> ${badge(x.status)}<small>${x.missing?.length ? `Thiếu ${x.missing.length} mục hồ sơ` : "Giữ số thứ tự, chưa giữ khung bay; cần hoàn tất hồ sơ"}${x.hold_until ? ` trước ${fmtTime(x.hold_until)}` : ""}</small></a>`).join("")}</div>` : ""}
      <div class="card stats"><div><b>${esc(customer.tier)}</b><span>Hạng khách hàng</span></div>
        <a href="#/requests"><b>${active.length}</b><span>Yêu cầu đang theo dõi</span></a>
        <div><b id="unread"></b><span>Thông báo chưa đọc</span></div></div>
      <div class="inline" style="justify-content:space-between"><h2>Thông báo</h2><button id="readall">Đánh dấu đã đọc hết</button></div>
      ${n.items.length ? [...groups].map(([k, l]) => `${one(l[0])}${l.length > 1 ? `<details class="older"><summary>${l.length - 1} thông báo trước của ${esc(k)}</summary>${l.slice(1).map(one).join("")}</details>` : ""}`).join("")
        : `<p class="muted">Chưa có thông báo.</p>`}`;
    const count = () => { const c = main.querySelectorAll(".notif:not(.read)").length; $("#unread").textContent = c; $("#readall").hidden = !c; };
    count();
    main.querySelectorAll(".notif:not(.read)").forEach((el) => el.addEventListener("click", async () => {
      if (el.classList.contains("read")) return;
      await api(`/v1/notifications/${el.dataset.id}/read`, { method: "POST" }); el.classList.add("read"); count();
    }));
    $("#readall").addEventListener("click", async () => {
      await api("/v1/notifications/read-all", { method: "POST" }); main.querySelectorAll(".notif").forEach((el) => el.classList.add("read")); count();
    });
  },

  async "/new"() {
    const { usable, pilots } = await lists();
    if (!usable.length || !pilots.length) {
      main.innerHTML = `<h1>Đặt lịch bay</h1><div class="card"><p>Cần khai trước khi đặt lịch:</p><ul>
        ${usable.length ? "" : `<li>Phương tiện bay: <a href="#/aircraft">khai phương tiện</a></li>`}
        ${pilots.length ? "" : `<li>Người điều khiển: <a href="#/pilots">khai người điều khiển</a></li>`}
        </ul><p class="muted">Sau đó nộp giấy tờ ở mục <a href="#/documents">Giấy tờ</a> để yêu cầu nhận số chính thức ngay.</p></div>`;
      return;
    }
    // Kỳ xếp lịch tự động chạy 16:00 các ngày làm việc và chỉ xếp khung từ ngày hôm sau: sau giờ chốt hoặc cuối tuần,
    // khung "ngày mai" không còn kỳ nào xếp. Lịch chỉ cho chọn từ ngày sớm nhất còn xếp được.
    const tomorrow = addDays(isoDay(new Date()), 1);
    const av0 = await api(`/v1/scheduling/availability?start=${tomorrow}&end=${tomorrow}`);
    const start = av0.earliest_schedulable_day || tomorrow;
    const lateNote = start > tomorrow ? `<div class="alert warn">Đã qua giờ chốt ${esc(av0.run_time || "16:00")} của kỳ xếp lịch hôm nay, hoặc hôm nay là ngày nghỉ.
      Kỳ xếp lịch tự động kế tiếp chỉ xếp được khung từ ngày ${fmtDate(`${start}T12:00:00`)}; khung sớm hơn sẽ không được xếp.
      Cần bay sớm hơn thì liên hệ Trưởng bộ phận quản lý hành lang.</div>` : "";
    // Ba bước: 1 phương tiện và người lái, 2 khối và ngày, 3 xác nhận. Nút đi tiếp và nút gửi luôn ở đáy màn hình.
    // Lựa chọn lần trước (phương tiện, người lái, nhóm, hình thức, khối) nhớ trên máy này.
    const last = JSON.parse(localStorage.getItem("b1.portal.lastBooking") || "{}");
    const opt = (v, t, sel) => `<option value="${v}" ${sel ? "selected" : ""}>${t}</option>`;
    main.innerHTML = `<h1>Đặt lịch bay</h1>
      <ol class="steps" id="steps"><li data-s="1">Phương tiện, người lái</li><li data-s="2">Khối và ngày</li><li data-s="3">Xác nhận</li></ol>
      <form class="card wizard" id="f" data-step="1">
        <fieldset class="step" data-s="1"><legend>Bước 1. Phương tiện và người lái</legend>
        <div class="grid2">
          <div><label>Phương tiện bay</label><select name="aircraft_id" required>${usable.map((a) => opt(a.id, `${esc(a.model || "")} · ${esc(a.uas_id)}`, a.id === last.aircraft_id)).join("")}</select>
            <small class="muted" id="acNote"></small></div>
          <div><label>Người điều khiển</label><select name="pilot_id" required>${pilots.map((p) => opt(p.id, esc(p.full_name), p.id === last.pilot_id)).join("")}</select></div>
          <div><label>Nhóm ưu tiên (Phụ lục 05)</label><select name="priority_group">${[1, 2, 3, 4].map((g) => `<option ${g === (last.priority_group || 3) ? "selected" : ""}>${g}</option>`).join("")}</select></div>
          <div id="basisBox" hidden><label>Căn cứ xin nhóm 1 hoặc 2 (công văn, nhiệm vụ…) *</label><input name="priority_basis" minlength="5" maxlength="300">
            <small class="muted">Trưởng bộ phận xác nhận thì nhóm này mới được tính; chưa xác nhận thì xét như nhóm 3.</small></div>
          <div><label>Hình thức bay</label><div class="inline"><label><input type="checkbox" name="bvlos" ${last.bvlos === false ? "" : "checked"}> Ngoài tầm nhìn</label></div></div>
        </div></fieldset>
        <fieldset class="step" data-s="2"><legend>Bước 2. Khối và ngày</legend>
        <h2>Khối</h2>
        <div class="inline">${["block-1", "block-2", "block-3", "block-4"].map((b, i) => {
          const open = params.open_blocks.includes(b), want = last.block_ids ? last.block_ids.includes(b) : i === 0;
          return `<label><input type="checkbox" name="block" value="${b}" ${open ? "" : "disabled"} ${want && open ? "checked" : ""}> Khối ${i + 1}${open ? "" : " (chưa mở)"}</label>`; }).join("")}</div>
        <h2>Khung bay</h2>
        <div class="inline">
          <div><label>Từ ngày</label><input type="date" name="from" value="${start}" min="${start}" max="${addDays(tomorrow, params.booking_window_days - 1)}"></div>
          <div><label>Số ngày (tối đa ${params.max_request_days})</label><select name="ndays">${[1, 2, 3, 4, 5].slice(0, params.max_request_days).map((n) => `<option>${n}</option>`).join("")}</select></div>
        </div>
        ${lateNote}
        <p class="muted">Chọn khung trong bảng. Mỗi khung ${params.slot_hours} giờ. Ô xám là khung đã kín. Mỗi khách giữ tối đa
          ${params.max_slots_per_customer_week} khung mỗi tuần trên một khối, tính cả yêu cầu đang chờ.</p>
        <div id="grid"></div></fieldset>
        <fieldset class="step" data-s="3"><legend>Bước 3. Xác nhận</legend>
        <div id="summary"></div>
        <div id="check"></div></fieldset>
        <div class="wizbar"><button type="button" id="back">Quay lại</button><span id="wizinfo" class="muted"></span>
          <button type="button" class="primary" id="next">Tiếp</button><button class="primary" id="submit" type="submit">Gửi yêu cầu</button></div>
      </form><div id="result"></div>`;
    const f = $("#f"), picked = new Set();
    const items = () => [...picked].map((k) => ({ day: k.split("|")[0], slot: Number(k.split("|")[1]) }));
    const blocks = () => [...f.querySelectorAll("input[name=block]:checked")].map((x) => x.value);
    let gridSeq = 0, checkSeq = 0;  // đổi ô nhanh: chỉ vẽ kết quả của lần hỏi sau cùng
    async function grid() {
      const seq = ++gridSeq;
      const wrong = !f.from.value ? "Chọn ngày bắt đầu." : f.from.value < f.from.min ? `Ngày sớm nhất đặt được là ${fmtDate(`${f.from.min}T12:00:00`)}.`
        : f.from.value > f.from.max ? `Chỉ đặt được đến ngày ${fmtDate(`${f.from.max}T12:00:00`)}.` : blocks().length ? "" : "Chọn ít nhất một khối.";
      if (wrong) { picked.clear(); $("#check").innerHTML = ""; $("#grid").innerHTML = `<div class="alert warn">${wrong}</div>`; return; }
      const from = f.from.value, to = addDays(from, Number(f.ndays.value) - 1);
      const av = (await api(`/v1/scheduling/availability?start=${from}&end=${to}`)).items;
      if (seq !== gridSeq) return;
      const days = [...new Set(av.map((x) => x.day))];
      for (const k of [...picked]) if (!days.includes(k.split("|")[0])) picked.delete(k);
      $("#grid").innerHTML = `<table class="slots"><tr><th></th>${params.slot_starts.map((s, i) => `<th>Khung ${i + 1}<br><span class="muted">${s}</span></th>`).join("")}</tr>
        ${days.map((d) => `<tr><th>${fmtDate(`${d}T12:00:00`)}</th>${av.filter((x) => x.day === d).map((x) => {
          const k = `${d}|${x.slot}`, free = blocks().every((b) => x.free_blocks.includes(b));
          if (!free) picked.delete(k);
          return `<td><button type="button" class="slot ${free ? "free" : "taken"} ${picked.has(k) ? "picked" : ""}" data-k="${k}" ${free ? "" : "disabled"}>
            ${picked.has(k) ? "Đã chọn" : free ? "Còn trống" : blocks().some((b) => x.area_blocks?.includes(b)) ? "Kín (bay khu vực)" : "Đã kín"}${x.waiting_items ? `<br><small>${x.waiting_items} đang chờ</small>` : ""}</button></td>`; }).join("")}</tr>`).join("")}</table>`;
      $("#grid").querySelectorAll(".slot.free").forEach((b) => b.addEventListener("click", () => { picked.has(b.dataset.k) ? picked.delete(b.dataset.k) : picked.add(b.dataset.k); grid(); }));
      info(); check();
    }
    async function check() {
      const box = $("#check"), seq = ++checkSeq;
      if (!picked.size) { box.innerHTML = ""; return; }
      const e = await api("/v1/scheduling/check", { method: "POST", body: { aircraft_id: f.aircraft_id.value, pilot_id: f.pilot_id.value,
        bvlos: f.bvlos.checked, items: items() } });
      if (seq !== checkSeq) return;
      box.innerHTML = (e.eligible ? `<div class="alert ok">Hồ sơ đủ điều kiện cho các ngày đã chọn. Yêu cầu sẽ nhận số thứ tự chính thức.</div>`
        : `<div class="alert warn">Hồ sơ còn thiếu. Vẫn gửi được: yêu cầu nhận số tạm và giữ thứ tự trong hàng chờ tối đa
          ${params.provisional_hold_workdays} ngày làm việc để bổ sung (không muộn hơn kỳ xếp lịch cuối trước ngày bay). Khung bay <strong>chưa được giữ</strong>: người khác vẫn có thể được xếp trước.${missingList(e.missing)}</div>`)
        + e.warnings.map((w) => `<div class="alert warn">${esc(w.message)}</div>`).join("");
    }
    // Bước hiện tại; đi tiếp chỉ khi bước này đủ.
    const go = (n) => {
      f.dataset.step = String(n);
      $("#steps").querySelectorAll("li").forEach((li) => { li.classList.toggle("on", li.dataset.s === String(n)); li.classList.toggle("done", Number(li.dataset.s) < n); });
      if (n === 3) summary();
      info(); scrollTo({ top: 0 });
    };
    const info = () => { $("#wizinfo").textContent = f.dataset.step === "2" ? `Đã chọn ${picked.size} khung` : ""; };
    function summary() {
      const ac = usable.find((a) => a.id === f.aircraft_id.value), pi = pilots.find((p) => p.id === f.pilot_id.value);
      $("#summary").innerHTML = `<dl class="sum"><dt>Phương tiện</dt><dd>${esc(ac?.model || "")} · <span class="mono">${esc(ac?.uas_id || "")}</span></dd>
        <dt>Người điều khiển</dt><dd>${esc(pi?.full_name || "")}</dd><dt>Nhóm ưu tiên</dt><dd>${esc(f.priority_group.value)}</dd>
        <dt>Hình thức</dt><dd>${f.bvlos.checked ? "Ngoài tầm nhìn" : "Trong tầm nhìn"}</dd><dt>Khối</dt><dd>${esc(blocksText(blocks()))}</dd>
        <dt>Khung bay</dt><dd>${items().map((i) => `${fmtDate(`${i.day}T12:00:00`)} khung ${i.slot + 1} (${params.slot_starts[i.slot]})`).join("<br>")}</dd></dl>`;
    }
    $("#next").addEventListener("click", () => {
      const s = Number(f.dataset.step);
      if (s === 1) {
        if (Number(f.priority_group.value) < 3 && f.priority_basis.value.trim().length < 5) { f.priority_basis.reportValidity(); return; }
        return go(2);
      }
      if (!blocks().length) return toast("Chọn ít nhất một khối");
      if (!picked.size) return toast("Chọn ít nhất một khung bay");
      go(3);
    });
    $("#back").addEventListener("click", () => go(Math.max(1, Number(f.dataset.step) - 1)));
    $("#steps").addEventListener("click", (e) => { const li = e.target.closest("li.done"); if (li) go(Number(li.dataset.s)); });
    let choose = !last.aircraft_id;  // chỉ chọn giúp một lần khi mở trang, không bao giờ đổi phương tiện khách đã chọn
    // Phương tiện đủ hồ sơ đứng đầu danh sách; phương tiện còn thiếu vẫn chọn được nhưng chỉ nhận số tạm.
    async function readiness() {
      const day = f.from.min, pilot = f.pilot_id.value;
      const res = await api("/v1/scheduling/check-aircraft", { method: "POST", body: { pilot_id: pilot, bvlos: f.bvlos.checked, item: { day, slot: 0 } } }).catch(() => null);
      if (!res) return;  // không hỏi được: giữ danh sách như cũ, bước 3 vẫn kiểm hồ sơ
      const ready = new Map(res.items.map((x) => [x.aircraft_id, x.eligible]));
      const ok = new Map(usable.map((a) => [a.id, !!ready.get(a.id)]));
      const cur = f.aircraft_id.value;
      const sorted = [...usable].sort((x, y) => ok.get(y.id) - ok.get(x.id));
      f.aircraft_id.innerHTML = `<optgroup label="Đủ hồ sơ">${sorted.filter((a) => ok.get(a.id)).map((a) => opt(a.id, `${esc(a.model || "")} · ${esc(a.uas_id)}`, a.id === cur)).join("")}</optgroup>`
        + (sorted.some((a) => !ok.get(a.id)) ? `<optgroup label="Còn thiếu hồ sơ (chỉ nhận số tạm)">${sorted.filter((a) => !ok.get(a.id)).map((a) => opt(a.id, `${esc(a.model || "")} · ${esc(a.uas_id)} · thiếu hồ sơ`, a.id === cur)).join("")}</optgroup>` : "");
      if (!ok.get(cur) && choose) { const first = sorted.find((a) => ok.get(a.id)); if (first) f.aircraft_id.value = first.id; }
      choose = false;
      const now = ok.get(f.aircraft_id.value);
      $("#acNote").textContent = now ? "" : "Phương tiện này còn thiếu hồ sơ với người lái đã chọn: yêu cầu chỉ nhận số tạm.";
    }
    f.pilot_id.addEventListener("change", readiness);
    f.aircraft_id.addEventListener("change", () => { choose = false; readiness(); });
    ["from", "ndays", "aircraft_id", "pilot_id", "bvlos"].forEach((n) => f[n].addEventListener("change", n === "from" || n === "ndays" ? grid : check));
    f.querySelectorAll("input[name=block]").forEach((x) => x.addEventListener("change", grid));
    f.priority_group.addEventListener("change", () => {
      const claim = Number(f.priority_group.value) < 3;
      $("#basisBox").hidden = !claim; f.priority_basis.required = claim;
    });
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!blocks().length) return toast("Chọn ít nhất một khối");
      if (!picked.size) return toast("Chọn ít nhất một khung bay");
      const body = { aircraft_id: f.aircraft_id.value, pilot_id: f.pilot_id.value, priority_group: Number(f.priority_group.value),
        bvlos: f.bvlos.checked, block_ids: blocks(), items: items() };
      if (body.priority_group < 3) body.priority_basis = f.priority_basis.value.trim();
      localStorage.setItem("b1.portal.lastBooking", JSON.stringify({ aircraft_id: body.aircraft_id, pilot_id: body.pilot_id,
        priority_group: body.priority_group, bvlos: body.bvlos, block_ids: body.block_ids }));
      $("#submit").disabled = true;
      try {
        const r = await api("/v1/scheduling/requests", { method: "POST", body });
        $("#result").innerHTML = r.provisional
          ? `<div class="alert warn"><strong>Đã nhận, cấp số tạm ${esc(r.queue_no)}.</strong> Hồ sơ còn thiếu, cần bổ sung trước ${fmtTime(r.hold_until)}.${missingList(r.missing)}</div>`
          : `<div class="alert ok"><strong>Đã nhận, số thứ tự ${esc(r.queue_no)}</strong> lúc ${fmtTime(r.queue_at)}. ${positions(r)} Kết quả xếp lịch có sau kỳ xếp lịch 16:00.</div>`;
        $("#result").innerHTML += (r.warnings || []).map((w) => `<div class="alert warn">${esc(w.message)}</div>`).join("");
        picked.clear();
      } catch (e) { $("#result").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
      finally { $("#submit").disabled = false; grid(); go(1); $("#result").scrollIntoView(); }
    });
    grid(); go(1); readiness();
    f.priority_group.dispatchEvent(new Event("change"));
  },

  async "/requests"() {
    const r = await api("/v1/scheduling/requests");
    main.innerHTML = `<h1>Yêu cầu của tôi</h1>${r.items.length ? `<table><tr><th>Số thứ tự</th><th>Nhận lúc</th><th>Khối</th><th>Trạng thái</th></tr>
      ${r.items.slice().reverse().map((x) => `<tr class="link" data-id="${x.id}"><td class="mono">${esc(x.queue_no)}${x.temp_no ? `<br><small class="muted">số tạm cũ ${esc(x.temp_no)}</small>` : ""}</td><td>${fmtTime(x.queue_at)}</td>
      <td>${esc(blocksText(x.block_ids))}</td><td>${badge(x.status)}</td></tr>`).join("")}</table>` : `<p class="muted">Chưa có yêu cầu. <a href="#/new">Đặt lịch bay</a></p>`}`;
    main.querySelectorAll("tr.link").forEach((tr) => tr.addEventListener("click", () => { location.hash = `#/requests/${tr.dataset.id}`; }));
  },

  async "/area"() {
    await areaPage(main, { api, esc, toast, badge, fmtTime, lists });
  },

  async "/requests/:id"(id) {
    const x = await api(`/v1/scheduling/requests/${id}`);
    const live = x.items.filter((i) => ["requested", "scheduled"].includes(i.status) && new Date(i.ends_at) > new Date());
    const canCancel = live.length && !["cancelled", "expired", "rejected"].includes(x.status);
    main.innerHTML = `<h1>Yêu cầu <span class="mono">${esc(x.queue_no)}</span> ${reqBadge(x)}</h1>
      ${x.missing?.length ? `<div class="alert warn">Hồ sơ còn thiếu, chưa bổ sung đủ thì yêu cầu không được xếp lịch.${missingList(x.missing)}</div>` : ""}
      <div class="card grid2">
        <div><label>Nhận lúc</label>${fmtTime(x.queue_at)}</div>
        ${x.temp_no ? `<div><label>Số tạm cũ</label><span class="mono">${esc(x.temp_no)}</span></div>` : ""}
        <div><label>Phương tiện</label><span class="mono">${esc(x.uas_id)}</span></div>
        <div><label>Nhóm ưu tiên · khối</label>${x.priority_group}${x.priority_group < 3 && !x.priority_confirmed
          ? ` <span class="badge warn">chờ Trưởng bộ phận xác nhận nhóm, tạm xét như nhóm 3</span>` : ""} · ${esc(blocksText(x.block_ids))}</div>
        ${x.area ? `<div><label>Vùng bay khu vực</label>${esc(x.area.name)} · ${x.area.area_km2} km² · ${x.area.floor_m}–${x.area.ceiling_m} m so với mặt đất</div>` : ""}
        ${x.status === "provisional" ? `<div><label>Hạn bổ sung hồ sơ</label>${fmtTime(x.hold_until)}</div>` : ""}
      </div>
      <h2>Khung bay</h2>
      <table><tr><th>Ngày</th><th>Giờ</th><th>Trạng thái</th><th>Vị trí chờ khung này</th><th>Ghi chú</th>${live.length > 1 ? "<th></th>" : ""}</tr>
      ${x.items.map((i) => `<tr><td>${fmtDate(i.starts_at)}</td><td>${fmtTime(i.starts_at).split(" ")[0]} – ${fmtTime(i.ends_at).split(" ")[0]}</td>
        <td>${badge(i.status)}</td><td>${i.position ?? "—"}</td><td>${esc(REASON[i.last_reason] || i.last_reason || "")}</td>
        ${live.length > 1 ? `<td>${live.includes(i) ? `<button class="danger" data-drop="${i.id}">Bỏ khung này</button>` : ""}</td>` : ""}</tr>`).join("")}</table>
      ${x.block_reasons.length ? `<h2>Lịch sử chặn</h2><table><tr><th>Lúc</th><th>Giai đoạn</th><th>Quy tắc</th><th>Chi tiết</th></tr>
        ${x.block_reasons.slice().reverse().map((b) => `<tr><td>${fmtTime(b.at)}</td><td>${esc({ submit: "Khi nộp", recheck: "Kiểm lại", run: "Kỳ xếp lịch", final: "Xác nhận T − 3", review: "Trưởng bộ phận", watch: "Hồ sơ thay đổi" }[b.stage] || b.stage)}</td>
        <td>${esc(RULE[b.rule] || b.rule)}</td><td>${esc(b.detail || "")}</td></tr>`).join("")}</table>` : ""}
      <p class="inline">${x.status === "provisional" ? `<button class="primary" id="recheck">Kiểm lại hồ sơ</button>` : ""}
        ${canCancel ? `<button class="danger" id="cancel">Huỷ yêu cầu</button>` : ""}</p><div id="msg"></div>`;
    main.querySelectorAll("[data-drop]").forEach((b) => b.addEventListener("click", async () => {
      const i = x.items.find((y) => y.id === b.dataset.drop);
      if (!window.confirm(`Bỏ khung ${fmtTime(i.starts_at)}? Các khung khác của yêu cầu giữ nguyên.`)) return;
      try { await api(`/v1/scheduling/requests/${id}/items/${i.id}/cancel`, { method: "POST" }); toast("Đã bỏ khung"); pages["/requests/:id"](id); }
      catch (e) { $("#msg").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
    }));
    $("#recheck")?.addEventListener("click", async () => {
      const r = await api(`/v1/scheduling/requests/${id}/recheck`, { method: "POST" });
      if (r.provisional) $("#msg").innerHTML = `<div class="alert warn">Hồ sơ vẫn thiếu.${missingList(r.missing)}</div>`;
      else { toast(`Đã nhận số chính thức ${r.queue_no}`); pages["/requests/:id"](id); }
    });
    $("#cancel")?.addEventListener("click", async () => {
      if (!window.confirm("Huỷ yêu cầu này?")) return;
      try { await api(`/v1/scheduling/requests/${id}/cancel`, { method: "POST" }); toast("Đã huỷ yêu cầu"); pages["/requests/:id"](id); }
      catch (e) { $("#msg").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
    });
  },

  async "/aircraft"() {
    const { aircraft } = await lists();
    main.innerHTML = `<h1>Phương tiện bay</h1>
      <table><tr><th>UAS ID</th><th>Số đăng ký VN</th><th>Mẫu</th><th>MTOW · tốc độ</th><th>Thiết bị quản lý hoạt động bay</th><th>Cấu hình</th><th></th></tr>
      ${aircraft.map((a) => `<tr><td class="mono">${esc(a.uas_id)}${a.retired ? ` <span class="badge bad">Ngừng dùng</span>` : ""}</td><td class="mono">${esc(a.vn_registration_no || "—")}</td><td>${esc(a.model || "")}</td>
        <td>${a.mtow_kg} kg · ${a.max_speed_ms} m/s</td><td>${esc(a.flight_mgmt_device_id || "—")} ${a.flight_mgmt_device_id ? (a.flight_mgmt_device_verified ? badge("verified") : badge("submitted")) : ""}</td>
        <td class="mono">${esc(a.config_ref)}</td><td><div class="inline"><button data-edit="${a.id}">Sửa…</button>
          ${a.vn_registration_no && !a.retired ? `<button data-verify="${a.id}">Tra I-02</button>` : ""}
          <button data-retire="${a.id}" class="${a.retired ? "" : "danger"}">${a.retired ? "Dùng lại" : "Ngừng dùng"}</button></div></td></tr>`).join("")}</table>
      <div id="editBox"></div>
      <h2>Thêm phương tiện</h2>
      <form class="card" id="f"><div class="grid2">
        <div><label>UAS ID (số sê-ri ANSI/CTA-2063-A)</label><input name="uas_id" required minlength="4" maxlength="24" pattern="[A-Za-z0-9 ]+" title="Chỉ gồm chữ cái không dấu và chữ số.">
          <small class="muted">Ghi đúng số trên nhãn máy: 4 ký tự mã hãng, 1 ký tự độ dài, rồi số máy. Ví dụ 1581F5FHD000000001AB.</small></div>
        <div><label>Số đăng ký Việt Nam</label><input name="vn_registration_no" maxlength="40"></div>
        <div><label>Mẫu</label><input name="model" maxlength="100"></div>
        <div><label>Khối lượng cất cánh tối đa (kg)</label><input name="mtow_kg" type="number" step="any" min="0.01" max="5000" required></div>
        <div><label>Tốc độ lớn nhất (m/s)</label><input name="max_speed_ms" type="number" step="any" min="0.1" max="200" required></div>
        <div><label>Thiết bị quản lý hoạt động bay</label><input name="flight_mgmt_device_id" maxlength="64"></div>
        <div><label>Phiên bản phần mềm bay tự động, cấu hình vô tuyến</label><input name="config_ref" maxlength="100" placeholder="fw-1.0/radio-A"></div>
        <div><label>Trạng thái</label><div class="inline"><label><input type="checkbox" name="in_testing" checked> Đang thử nghiệm</label></div></div>
      </div><p class="muted">Khối lượng và "Đang thử nghiệm" quyết định giấy tờ phải nộp; Trưởng bộ phận đối chiếu với máy thật. Đổi cấu hình sau khi đã thử CT-1…8 sẽ làm kết quả cũ mất hiệu lực.</p><button class="primary">Thêm</button></form>`;
    main.querySelectorAll("[data-verify]").forEach((b) => b.addEventListener("click", async () => {
      const r = await api(`/v1/registry/aircraft/${b.dataset.verify}/verify-registration`, { method: "POST" });
      toast(r.verified ? "Đã xác nhận đăng ký qua I-02" : `Không xác nhận được: ${r.problems.join("; ")}`); pages["/aircraft"]();
    }));
    main.querySelectorAll("[data-retire]").forEach((b) => b.addEventListener("click", async () => {
      const a = aircraft.find((x) => x.id === b.dataset.retire);
      if (!a.retired && !window.confirm(`Ngừng dùng ${a.uas_id}? Phương tiện không đặt lịch được nữa cho tới khi bấm Dùng lại. Hồ sơ và lịch sử vẫn giữ.`)) return;
      try { await api(`/v1/registry/aircraft/${a.id}`, { method: "PATCH", body: { retired: !a.retired } }); toast(a.retired ? "Đã dùng lại" : "Đã ngừng dùng"); pages["/aircraft"](); }
      catch (e) { toast(e.message); }
    }));
    main.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => editAircraft(aircraft.find((x) => x.id === b.dataset.edit))));
    $("#f").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const d = formData(ev.target); d.in_testing = ev.target.in_testing.checked; d.mtow_kg = Number(d.mtow_kg); d.max_speed_ms = Number(d.max_speed_ms);
      try {
        const a = await api("/v1/registry/aircraft", { method: "POST", body: d });
        await pages["/aircraft"]();
        toast("Đã thêm phương tiện");
        if (a.warnings?.length) $("h1", main).insertAdjacentHTML("afterend", a.warnings.map((w) => `<div class="alert warn">Đã thêm, nhưng cần kiểm lại: ${esc(w)}</div>`).join(""));
      }
      catch (e) { toast(e.message); }
    });
  },

  async "/pilots"() {
    const { pilots } = await lists();
    main.innerHTML = `<h1>Người điều khiển</h1>
      <table><tr><th>Họ tên</th><th>Mã định danh</th></tr>${pilots.map((p) => `<tr><td>${esc(p.full_name)}</td><td class="mono">${esc(p.unified_id || "—")}</td></tr>`).join("")}</table>
      <h2>Thêm người điều khiển</h2>
      <form class="card" id="f"><div class="grid2"><div><label>Họ tên</label><input name="full_name" required maxlength="200"></div>
        <div><label>Mã định danh thống nhất</label><input name="unified_id" maxlength="64"></div></div><p><button class="primary">Thêm</button></p></form>`;
    $("#f").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      try { await api("/v1/registry/pilots", { method: "POST", body: formData(ev.target) }); toast("Đã thêm"); pages["/pilots"](); }
      catch (e) { toast(e.message); }
    });
  },

  async "/documents"() {
    const [{ aircraft, pilots }, docs] = await Promise.all([lists(), api("/v1/registry/documents")]);
    const owner = (d) => d.owner_type === "customer" ? customer.name
      : d.owner_type === "aircraft" ? (aircraft.find((a) => a.id === d.owner_id)?.uas_id || "") : (pilots.find((p) => p.id === d.owner_id)?.full_name || "");
    main.innerHTML = `<h1>Giấy tờ</h1>
      <table><tr><th>Loại</th><th>Số</th><th>Của</th><th>Hiệu lực</th><th>Trạng thái</th></tr>
      ${docs.items.map((d) => `<tr><td>${esc(DOC_KINDS[d.kind] || d.kind)}</td><td class="mono">${esc(d.number)}</td><td>${esc(owner(d))}</td>
        <td>${fmtDate(d.valid_from)} – ${d.valid_to ? fmtDate(d.valid_to) : "không thời hạn"}</td><td>${badge(d.status)} ${d.verified_via === "I-02" ? '<span class="badge">I-02</span>' : ""}${d.valid_to && new Date(d.valid_to) < new Date() ? ' <span class="badge bad">Hết hiệu lực</span>' : ""}
        ${d.note && d.status === "rejected" ? `<br><small>Lý do: ${esc(d.note)}</small>` : ""}</td></tr>`).join("")}</table>
      <h2>Nộp giấy tờ</h2>
      <form class="card" id="f"><div class="grid2">
        <div><label>Loại</label><select name="kind">${DOC_GROUPS.map(([g, ks]) => `<optgroup label="${g}">${ks.map((k) => `<option value="${k}">${DOC_KINDS[k]}</option>`).join("")}</optgroup>`).join("")}</select></div>
        <div><label>Của</label><select name="owner" required></select><small class="muted" id="noowner" hidden></small></div>
        <div><label>Số</label><input name="number" required maxlength="80"></div>
        <div><label>Hiệu lực từ</label><input name="valid_from" type="date"></div>
        <div><label>Hiệu lực đến</label><input name="valid_to" type="date"></div>
      </div><p class="muted">Giấy tờ được tính khi cán bộ hành lang đã xác nhận. Tải tệp lên sẽ có ở bản sau.</p><button class="primary">Nộp</button></form>`;
    const f = $("#f"), owners = {
      customer: [[`customer|${customer.id}`, `Khách hàng: ${customer.name} (dùng cho mọi phương tiện)`]],
      aircraft: aircraft.filter((a) => !a.retired).map((a) => [`aircraft|${a.id}`, `Phương tiện: ${a.uas_id}`]),
      pilot: pilots.map((p) => [`pilot|${p.id}`, `Người điều khiển: ${p.full_name}`]) };
    const fillOwners = () => {
      const types = DOC_GROUPS.find(([, ks]) => ks.includes(f.kind.value))[2], opts = types.flatMap((t) => owners[t]);
      f.owner.innerHTML = opts.map(([v, t]) => `<option value="${v}">${esc(t)}</option>`).join("");
      $("#noowner").hidden = !!opts.length;
      $("#noowner").innerHTML = opts.length ? "" : types[0] === "pilot" ? `Chưa có người điều khiển: <a href="#/pilots">khai trước</a>.` : `Chưa có phương tiện: <a href="#/aircraft">khai trước</a>.`;
    };
    f.kind.addEventListener("change", fillOwners); fillOwners();
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (f.valid_from.value && f.valid_to.value && f.valid_to.value < f.valid_from.value) return toast("Ngày hết hiệu lực phải sau ngày bắt đầu");
      const d = formData(ev.target); const [owner_type, owner_id] = d.owner.split("|"); delete d.owner;
      if (d.valid_from) d.valid_from = `${d.valid_from}T00:00:00+07:00`;
      if (d.valid_to) d.valid_to = `${d.valid_to}T23:59:59+07:00`;
      try { await api("/v1/registry/documents", { method: "POST", body: { ...d, owner_type, owner_id } }); toast("Đã nộp, chờ cán bộ xác nhận"); pages["/documents"](); }
      catch (e) { toast(e.message); }
    });
  },
};

// Sửa phương tiện đã khai. UAS ID gắn với máy thật nên không sửa: khai nhầm thì ngừng dùng rồi khai máy mới.
function editAircraft(a) {
  $("#editBox").innerHTML = `<h2>Sửa phương tiện <span class="mono">${esc(a.uas_id)}</span></h2>
    <form class="card" id="ef"><div class="grid2">
      <div><label>Số đăng ký Việt Nam</label><input name="vn_registration_no" value="${esc(a.vn_registration_no || "")}"></div>
      <div><label>Thiết bị quản lý hoạt động bay</label><input name="flight_mgmt_device_id" value="${esc(a.flight_mgmt_device_id || "")}"></div>
      <div><label>Phiên bản phần mềm bay tự động, cấu hình vô tuyến</label><input name="config_ref" value="${esc(a.config_ref || "")}"></div>
      <div><label>Trạng thái</label><div class="inline"><label><input type="checkbox" name="in_testing" ${a.in_testing ? "checked" : ""}> Đang thử nghiệm</label></div></div>
    </div><p class="muted">Đổi mã thiết bị thì Trưởng bộ phận phải xác nhận lại thiết bị. Đổi cấu hình thì kết quả CT-1…8 cũ hết hiệu lực. UAS ID không sửa được: khai nhầm thì ngừng dùng rồi khai máy mới.</p>
    <div id="eerr"></div><div class="inline"><button class="primary">Lưu</button><button type="button" id="ecancel">Thôi</button></div></form>`;
  $("#editBox").scrollIntoView({ behavior: "smooth" });
  $("#ecancel").addEventListener("click", () => { $("#editBox").innerHTML = ""; });
  $("#ef").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const body = {};  // chỉ gửi ô đã đổi, để không làm mất hiệu lực thứ không sửa
    for (const k of ["vn_registration_no", "flight_mgmt_device_id", "config_ref"]) if (ev.target[k].value.trim() !== (a[k] || "")) body[k] = ev.target[k].value.trim();
    if (ev.target.in_testing.checked !== a.in_testing) body.in_testing = ev.target.in_testing.checked;
    if (!Object.keys(body).length) { $("#editBox").innerHTML = ""; return; }
    try { await api(`/v1/registry/aircraft/${a.id}`, { method: "PATCH", body }); toast("Đã lưu"); pages["/aircraft"](); }
    catch (e) { $("#eerr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  });
}

// ---------- khung ----------
async function route() {
  const h = location.hash.replace(/^#/, "") || "/";
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === `#${h}` || (h.startsWith("/requests/") && a.getAttribute("href") === "#/requests")));
  const m = h.match(/^\/requests\/([0-9a-f-]{36})$/);
  main.style.maxWidth = "";
  showSuspended();
  // Khách có thể bị tạm ngừng hoặc mở lại khi trang đang mở: đọc lại mỗi lần chuyển trang.
  api("/v1/registry/customers/me").then((c) => { customer = c; showSuspended(); }).catch(() => {});
  try { await (m ? pages["/requests/:id"](m[1]) : (pages[h] || pages["/"])()); main.focus(); }
  catch (e) { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
}

// Khách bị tạm ngừng: mọi trang đều nói rõ lý do và liên hệ ai.
function showSuspended() {
  $("#suspended")?.remove();
  if (customer?.status !== "suspended") return;
  const d = document.createElement("div");
  d.id = "suspended"; d.className = "alert bad"; d.style.margin = "10px 20px 0"; d.setAttribute("role", "alert");
  d.innerHTML = `<strong>Khách hàng đang bị tạm ngừng.</strong> ${customer.status_note ? `Lý do: ${esc(customer.status_note)}. ` : ""}Bạn vẫn xem được hồ sơ, nhưng
    không nộp được yêu cầu bay và giấy tờ mới; chuyến đã xếp không được cất cánh. Liên hệ Trưởng bộ phận quản lý hành lang.`;
  $(".layout").before(d);
}

async function start() {
  vietnameseHints();
  let signedIn;
  try { signedIn = await init(); } catch (e) { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; return; }
  if (!signedIn) {
    $("#nav").style.visibility = "hidden";
    main.innerHTML = `<div class="login card"><h1>Cổng khách hàng B1</h1><p>Đặt lịch bay, theo dõi hồ sơ và kết quả xếp lịch tại hành lang thử nghiệm Tây Ninh.</p>
      <p><button class="primary" id="login">Đăng nhập</button></p><p><a href="/">Chọn vai trò khác</a></p></div>`;
    $("#login").addEventListener("click", login);
    return;
  }
  try {
    me = await api("/v1/me");
    if (!me.roles.some((r) => ROLES[r]?.[1] === "customer")) {
      main.innerHTML = `<div class="login card"><h1>Đây là tài khoản quản lý</h1>
        <p>Bạn chọn vai trò khách hàng, nhưng tài khoản ${esc(me.display_name)} thuộc nhóm quản lý.</p>
        <p><a class="button primary" href="/ops/?login=sso">Sang trang quản lý</a></p></div>`;
      $("#nav").style.visibility = "hidden";
      $("#who").innerHTML = `<button id="out">Đăng xuất</button>`; $("#out").addEventListener("click", logout);
      return;
    }
    customer = await api("/v1/registry/customers/me");
    params = await api("/v1/scheduling/params");
  } catch (e) {
    main.innerHTML = /chưa được cấp/.test(e.message)
      ? `<div class="card"><h1>Chưa có tài khoản B1</h1><p>Bạn đã đăng nhập nhưng chưa được cấp quyền vào B1.</p>
          <p><a class="button primary" href="/portal/register">Gửi yêu cầu cấp tài khoản</a></p></div>`
      : `<div class="alert bad">${esc(e.message)}. Tài khoản cần được bộ phận quản lý hành lang cấp và gắn với khách hàng.</div>`;
    $("#who").innerHTML = `<button id="out">Đăng xuất</button>`; $("#out").addEventListener("click", logout);
    return;
  }
  $("#who").innerHTML = `<span>${esc(me.display_name)} · ${esc(customer.name)}</span><button id="out">Đăng xuất</button>`;
  $("#out").addEventListener("click", logout);
  window.addEventListener("hashchange", route);
  route();
}
start();
