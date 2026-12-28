// Duyệt hồ sơ (F-01) cho cán bộ: Trưởng bộ phận xác nhận giấy tờ, thiết bị quản lý hoạt động bay, lập hồ sơ khách hàng, xem
// yêu cầu bay còn thiếu gì, duyệt (xếp ngay) hoặc từ chối yêu cầu đủ hồ sơ; Kỹ thuật viên bay thử ghi kết quả CT-1…8.
// Yêu cầu không được duyệt tay vẫn được kỳ xếp lịch 16:00 tự xếp. Mọi thao tác ghi cần MFA, có nhật ký.
import { accessToken, init, login, logout } from "./auth.js";
import { shareMe } from "./roles.js";
import { errorText, sendOnce, vietnameseHints } from "./forms.js";

const $ = (s, el = document) => el.querySelector(s);
const main = $("#main"), dlg = $("#dlg");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const when = (t) => t ? new Date(t).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false }) : "—";
const day = (t) => t ? new Date(t).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric" }) : "—";
const dayStr = (s) => s ? s.split("-").reverse().join("/") : "—";
const toast = (m) => { const d = document.createElement("div"); d.textContent = m; $("#toast").append(d); setTimeout(() => d.remove(), 6000); };
const blockLabel = (b) => /^block-\d+$/.test(b) ? `Khối ${b.slice(6)}` : b;

const DOC_KINDS = {
  registration_certificate: "Giấy chứng nhận đăng ký", temporary_registration: "Đăng ký tạm thời",
  technical_status_certificate: "Giấy xác nhận tình trạng kỹ thuật", pilot_licence: "Giấy phép người điều khiển",
  test_permit: "Giấy phép thử nghiệm", flight_permit: "Phép bay", insurance: "Bảo hiểm",
};
const STATUS = {
  provisional: ["Số tạm, hồ sơ chưa đủ", "warn"], scheduled: ["Đã xếp lịch", "ok"], queued: ["Đủ hồ sơ, chờ kỳ xếp lịch", "ok"], expired: ["Hết hạn bổ sung hồ sơ", "bad"], partial: ["Xếp được một phần", "warn"],
  submitted: ["Chờ xác nhận", "warn"], verified: ["Đã xác nhận", "ok"], rejected: ["Bị từ chối", "bad"],
  active: ["Hoạt động", "ok"], suspended: ["Tạm ngừng", "bad"],
};
const RULE = { OWNERSHIP: "Phương tiện, người điều khiển không hợp lệ", REGISTRATION: "Đăng ký phương tiện",
  TECHNICAL_STATUS: "Giấy xác nhận tình trạng kỹ thuật", PILOT_LICENCE: "Giấy phép người điều khiển",
  FLIGHT_MGMT_DEVICE: "Thiết bị quản lý hoạt động bay chưa xác nhận", PERMIT: "Giấy phép thử nghiệm hoặc phép bay",
  CONFORMANCE: "Kết quả CT", INSURANCE: "Bảo hiểm", PERMIT_SCOPE: "Phạm vi giấy phép bay (vùng, trần, giờ)" };
const OWNER = { aircraft: "Phương tiện", pilot: "Người điều khiển", customer: "Khách hàng" };
const CT = ["CT-1", "CT-2", "CT-3", "CT-4", "CT-5", "CT-6", "CT-7", "CT-8"];
const badge = (s) => { const [t, c] = STATUS[s] || [s, ""]; return `<span class="badge ${c}">${esc(t)}</span>`; };

async function api(path, opts = {}) {
  return (opts.method || "GET") === "GET" ? send(path, opts) : sendOnce(`${opts.method} ${path} ${JSON.stringify(opts.body ?? null)}`, () => send(path, opts));
}
async function send(path, opts) {
  const tok = await accessToken();
  if (!tok) { await login(); throw new Error("cần đăng nhập"); }
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
                                body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(errorText(data?.detail, r.status));
  return data;
}

let me, head = false, tech = false;

// ---------- khung trang: thẻ + định tuyến theo #hash ----------
async function route() {
  const [tab, id] = location.hash.replace(/^#\/?/, "").split("/");
  const cur = tab || (head ? "todo" : "ct");
  const tabs = [["todo", "Việc cần làm"], ["customers", "Khách hàng"], ["ct", "Kết quả CT-1…8"], ["settings", "Cài đặt xếp lịch"]];
  main.innerHTML = `<div class="tabs" role="tablist">${tabs.map(([k, t]) =>
      `<button role="tab" data-tab="${k}" aria-selected="${cur === k}">${t}${k === "todo" ? ` <span class="badge warn" id="ntodo" hidden></span>` : ""}</button>`).join("")}</div>
    ${(head || tech) && !me.mfa ? `<div class="alert warn">Phiên này đăng nhập không có mã xác thực đa yếu tố: chỉ xem được. Muốn xác nhận hoặc ghi kết quả, đăng xuất rồi đăng nhập lại với mã OTP.</div>` : ""}
    <div id="pane"></div>`;
  main.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => { location.hash = `#/${b.dataset.tab}`; }));
  try { await ({ todo, customers, ct, settings })[cur]?.(id); } catch (e) { $("#pane").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
}
const reload = () => route();

// ---------- Việc cần làm ----------
const loadTodo = () => Promise.all([api("/v1/scheduling/requests?status=provisional,queued,partial&open=true&with_missing=true"),
  api("/v1/registry/review"), api("/v1/scheduling/at-risk")]);
let seen = "";  // dữ liệu bảng Việc cần làm đang hiện, để biết khi nào có thay đổi

// Khách nộp giấy, Kỹ thuật viên ghi CT: bảng tự cập nhật mỗi 30 giây khi trang đang mở và không có hộp thoại nào đang dùng.
async function poll() {
  const tab = location.hash.replace(/^#\/?/, "").split("/")[0] || (head ? "todo" : "ct");
  if (document.hidden || dlg.open) return;
  try {
    if (tab === "todo") {
      const now = await loadTodo();
      if (JSON.stringify(now) === seen || dlg.open || !$("#ntodo")) return;
      const y = window.scrollY;
      await todo(null, now); window.scrollTo(0, y); toast("Danh sách vừa cập nhật");
    } else if (tab === "ct" && $("#pick")) {
      const [ac, cs] = await Promise.all([api("/v1/registry/aircraft"), api("/v1/registry/customers")]);
      const have = new Set([...$("#pick").options].map((o) => o.value));
      for (const x of ac.items) if (!have.has(x.id) && !x.retired) $("#pick").add(new Option(`${x.uas_id} · ${x.model || ""} · ${cs.items.find((c) => c.id === x.customer_id)?.name || ""}`, x.id));
    }
  } catch { /* mất mạng tạm thời: lần sau thử lại */ }
}

async function todo(_id, data) {
  data ||= await loadTodo();
  seen = JSON.stringify(data);
  const [rq, rv, risk] = data;
  const reqs = rq.items.slice().sort((a, b) => a.rank - b.rank);  // đúng thứ tự kỳ xếp lịch sẽ xét
  const n = rv.documents.length + rv.devices.length + risk.items.length;
  $("#ntodo").textContent = n; $("#ntodo").hidden = !n;
  $("#pane").innerHTML = `
    ${risk.items.length ? `<div class="card" id="risk"><h2 style="margin-top:0">Chuyến đã xếp nhưng hồ sơ không còn đủ <span class="badge bad">${risk.items.length}</span></h2>
      <p class="muted">B1 giữ lịch và đã báo khách, nhưng không cho phép cất cánh khi hồ sơ còn thiếu. Nhắc khách bổ sung (khách đang tạm ngừng thì mở lại khách hàng), hoặc từ chối yêu cầu để trả khung${head ? "" : " (Trưởng bộ phận)"}.</p>
      <table class="acts"><tr><th>Số thứ tự</th><th>Khách hàng</th><th>Phương tiện</th><th>Khung bay</th><th>Hồ sơ thiếu</th>${head ? "<th></th>" : ""}</tr>
        ${risk.items.map((x) => `<tr class="link" data-cust="${x.customer_id}"><td class="mono">${esc(x.queue_no)}</td><td>${esc(x.customer_name || "")}</td><td class="mono">${esc(x.uas_id)}</td>
          <td>${esc(slotText(x.item))}<br><small class="muted">${x.block_ids.map((b) => esc(blockLabel(b))).join(", ")}</small></td><td>${missingCell(x.missing, false)}</td>
          ${head ? `<td><button class="danger" data-rejectrisk="${x.request_id}">Từ chối…</button></td>` : ""}</tr>`).join("")}</table></div>` : ""}
    <div class="card"><h2 style="margin-top:0">Yêu cầu bay đang chờ</h2>
      <p class="muted">Hồ sơ còn thiếu: xác nhận giấy tờ và thiết bị ở hai bảng dưới (kết quả CT-1…8 do Kỹ thuật viên bay thử ghi).
        Cột "Hồ sơ còn thiếu" chia theo người phải làm: chờ bạn xác nhận, chờ Kỹ thuật viên, hay chờ khách nộp.
        Hồ sơ đủ: bấm <strong>Duyệt</strong> để xếp lịch ngay, không chờ kỳ 16:00; khung đã có người giữ thì không xếp được (ai duyệt trước được khung trước).
        Yêu cầu không duyệt tay vẫn được kỳ xếp lịch 16:00 tự xếp theo thứ tự ưu tiên.
        Khách xin nhóm ưu tiên 1, 2 phải nêu căn cứ; chưa <strong>xác nhận nhóm</strong> thì B1 xét như nhóm 3.</p>
      ${reqs.length ? `<table class="acts"><tr><th>Số thứ tự</th><th>Khách hàng</th><th>Phương tiện</th><th>Khung bay</th><th>Khối</th><th>Nhóm</th><th>Trạng thái</th><th>Hồ sơ còn thiếu</th>${head ? "<th></th>" : ""}</tr>
        ${reqs.map((r) => { const live = r.items.filter((i) => i.status !== "cancelled");  // bỏ khung khách đã rút, đã thay
          const ds = [...new Set(live.map((i) => i.day))].sort();
          const waiting = dossier(r, rv), nw = waiting.docs.length + (waiting.device ? 1 : 0);
          const blocked = r.hold_expired ? "Đã quá hạn bổ sung hồ sơ, khách phải nộp yêu cầu mới" : r.missing.length ? "Còn thiếu hồ sơ, chưa duyệt được" : "";
          return `<tr class="link" data-cust="${r.customer_id}"><td class="mono">${esc(r.queue_no)}</td><td>${esc(r.customer_name || "")}</td><td class="mono">${esc(r.uas_id)}</td>
          <td>${dayStr(ds[0])}${ds.length > 1 ? ` – ${dayStr(ds.at(-1))}` : ""} · ${live.length} khung${r.rivals.length ? `<br><span class="badge warn">${r.rivals.length} yêu cầu khác cùng khung</span>` : ""}</td><td>${r.block_ids.map((b) => esc(blockLabel(b))).join(", ")}</td>
          <td>${groupCell(r)}</td>
          <td>${reqBadge(r)}${r.provisional && r.hold_until && !r.hold_expired ? `<br><small class="muted">giữ số thứ tự đến ${when(r.hold_until)}</small>` : ""}</td>
          <td>${r.missing.length ? missingCell(r.missing) : `<span class="badge ok">Đủ</span>`}
            ${r.exemptions?.length ? `<br><span class="badge warn">miễn giấy tờ theo khai báo</span>` : ""}
            ${head && nw ? `<p style="margin:6px 0 0"><button data-dossier="${r.id}">Xác nhận hồ sơ (${nw})…</button></p>` : ""}
            ${r.insurance_due ? `<br><small class="muted">Chưa có bảo hiểm: phải có trước ${dayStr(r.insurance_due)}, nếu không khung bị huỷ</small>` : ""}</td>
          ${head ? `<td><div class="row"><button class="primary" data-approve="${r.id}" ${blocked ? `disabled title="${blocked}"` : ""}>Duyệt…</button><button class="danger" data-rejectreq="${r.id}">Từ chối…</button></div>
            ${blocked ? `<small class="muted">${blocked}</small>` : ""}</td>` : ""}</tr>`; }).join("")}
        </table><p class="muted">Bấm một dòng để mở hồ sơ khách hàng.</p>` : `<p class="muted">Không có yêu cầu bay nào đang chờ.</p>`}
    </div>
    <div class="card"><h2 style="margin-top:0">Giấy tờ chờ xác nhận <span class="badge ${rv.documents.length ? "warn" : ""}">${rv.documents.length}</span></h2>${docTable(rv.documents, true)}</div>
    <div class="card"><h2 style="margin-top:0">Thiết bị quản lý hoạt động bay chưa xác nhận <span class="badge ${rv.devices.length ? "warn" : ""}">${rv.devices.length}</span></h2>
      ${rv.devices.length ? `<table class="acts"><tr><th>Khách hàng</th><th>Phương tiện (UAS ID)</th><th>Số đăng ký VN</th><th>Mã thiết bị</th><th></th></tr>
        ${rv.devices.map((a) => `<tr><td>${esc(a.customer_name || "")}</td><td class="mono">${esc(a.uas_id)}</td><td class="mono">${esc(a.vn_registration_no || "—")}</td>
          <td class="mono">${esc(a.flight_mgmt_device_id)}</td><td>${deviceButtons(a)}</td></tr>`).join("")}</table>`
        : `<p class="muted">Không có thiết bị nào chờ xác nhận.</p>`}
    </div>`;
  $("#pane").querySelectorAll("tr.link").forEach((tr) => tr.addEventListener("click", () => { location.hash = `#/customers/${tr.dataset.cust}`; }));
  wireDocs(rv.documents); wireDevices();
  $("#pane").querySelectorAll("[data-approve]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); approveDlg(reqs.find((r) => r.id === b.dataset.approve)); }));
  $("#pane").querySelectorAll("[data-dossier]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); const r = reqs.find((x) => x.id === b.dataset.dossier); dossierDlg(r, dossier(r, rv)); }));
  $("#pane").querySelectorAll("[data-group]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); groupDlg(reqs.find((r) => r.id === b.dataset.group)); }));
  $("#pane").querySelectorAll("[data-rejectrisk]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation();
    rejectReqDlg({ ...risk.items.find((x) => x.request_id === b.dataset.rejectrisk), id: b.dataset.rejectrisk }); }));
  $("#pane").querySelectorAll("[data-rejectreq]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); rejectReqDlg(reqs.find((r) => r.id === b.dataset.rejectreq)); }));
}

// Cột "Hồ sơ còn thiếu" chia theo người phải làm: Trưởng bộ phận có việc ngay, hay phải chờ Kỹ thuật viên, chờ khách nộp.
const WAIT = { reopen: ["Chờ mở lại khách hàng (đang tạm ngừng)", "bad"], head: ["Chờ bạn xác nhận (đã nộp, đã khai)", "warn"], technician: ["Chờ Kỹ thuật viên bay thử ghi CT", ""],
  customer: ["Chờ khách nộp hoặc khai bổ sung", "bad"] };
function missingCell(missing, hint = true) {
  const groups = ["reopen", "head", "technician", "customer"].map((w) => [w, missing.filter((m) => (m.waiting_on || "customer") === w)]).filter(([, l]) => l.length);
  const noneForHead = !groups.some(([w]) => w === "head" || w === "reopen");
  return groups.map(([w, l]) => `<div class="mgrp"><span class="badge ${WAIT[w][1]}">${WAIT[w][0]}</span><ul class="miss">${l.map((m) =>
      `<li>${esc(RULE[m.rule] || m.rule)}${m.detail ? `: <span class="muted">${esc(m.detail)}</span>` : ""}</li>`).join("")}</ul></div>`).join("")
    + (hint && noneForHead ? `<p class="muted" style="margin:4px 0 0">Chưa có việc cho Trưởng bộ phận lúc này. Khách nộp xong, giấy tờ hiện ở bảng "Giấy tờ chờ xác nhận".</p>` : "");
}

const reqBadge = (r) => r.hold_expired ? badge("expired") : r.status === "queued" && r.missing.length ? `<span class="badge bad">Đang chờ, thiếu hồ sơ</span>`
  : r.status === "provisional" && !r.missing.length ? `<span class="badge ok">Số tạm, hồ sơ đã đủ</span>` : badge(r.status);
const groupCell = (r) => r.priority_group < 3 && !r.priority_confirmed
  ? `${r.priority_group} <span class="badge warn">chưa xác nhận</span>${r.priority_basis ? `<br><small class="muted">${esc(r.priority_basis)}</small>` : ""}${head ? `<br><button data-group="${r.id}">Xét nhóm…</button>` : ""}`
  : `${r.priority_group}`;

// Giấy tờ được miễn chỉ vì khách tự khai khối lượng, trạng thái thử nghiệm: người duyệt phải đối chiếu.
const exemptNote = (r) => r.exemptions?.length ? `<div class="alert warn"><strong>Đối chiếu với máy thật trước khi duyệt:</strong><ul>${r.exemptions.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "";

// Mọi giấy tờ và thiết bị đang chờ xác nhận của một yêu cầu, trên một màn hình.
const dossier = (r, rv) => ({ docs: rv.documents.filter((d) => [r.aircraft_id, r.pilot_id, r.customer_id].includes(d.owner_id)), device: rv.devices.find((a) => a.id === r.aircraft_id) });

function dossierDlg(r, w) {
  dlg.innerHTML = `<form method="dialog" id="df"><h2 style="margin-top:0">Hồ sơ chờ xác nhận của <span class="mono">${esc(r.queue_no)}</span></h2>
    <p>${esc(r.customer_name || "")} · <span class="mono">${esc(r.uas_id)}</span></p>
    <p class="muted">Đối chiếu từng mục với bản khách gửi rồi đánh dấu. Mục không đánh dấu giữ nguyên; muốn từ chối, xem ghi chú hoặc ghi phạm vi bay thì mở riêng ở bảng Giấy tờ chờ xác nhận.</p>
    <table><tr><th>Đúng</th><th>Mục</th><th>Của</th><th>Số</th><th>Hiệu lực</th></tr>
      ${w.docs.map((d) => `<tr data-row="${d.id}"><td><input type="checkbox" value="${d.id}" id="k${d.id}"></td><td><label for="k${d.id}" style="color:inherit;font-size:inherit">${esc(DOC_KINDS[d.kind] || d.kind)}</label>
        ${r.kind === "area" && ["flight_permit", "test_permit"].includes(d.kind) && !d.scope ? `<small class="muted">bay khu vực cần ghi phạm vi: mở riêng</small>` : ""}${d.file_ref ? `<small class="mono">${esc(d.file_ref)}</small>` : ""}</td>
        <td>${esc(OWNER[d.owner_type])}: ${esc(d.owner_label || "")}</td><td class="mono">${esc(d.number)}</td><td>${day(d.valid_from)} – ${day(d.valid_to)}</td></tr>`).join("")}
      ${w.device ? `<tr data-row="device"><td><input type="checkbox" value="device" id="kdev"></td><td><label for="kdev" style="color:inherit;font-size:inherit">Thiết bị quản lý hoạt động bay</label></td><td>Phương tiện: ${esc(r.uas_id)}</td><td class="mono">${esc(w.device.flight_mgmt_device_id)}</td><td>—</td></tr>` : ""}</table>
    ${exemptNote(r)}
    <div id="derr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="dc">Đóng</button><button class="primary" type="submit">Xác nhận mục đã đánh dấu</button></div></form>`;
  $("#dc").addEventListener("click", () => { dlg.close(); reload(); });
  $("#df").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const picked = [...dlg.querySelectorAll("input:checked:not(:disabled)")];
    if (!picked.length) { $("#derr").innerHTML = `<div class="alert warn">Chưa đánh dấu mục nào.</div>`; return; }
    const errs = [];
    for (const c of picked) {
      try {
        if (c.value === "device") await api(`/v1/registry/aircraft/${r.aircraft_id}/verify-device`, { method: "POST" });
        else await api(`/v1/registry/documents/${c.value}/verify`, { method: "POST", body: { decision: "verified" } });
        c.disabled = true;
      } catch (e) { c.checked = false; errs.push(e.message); }
    }
    if (errs.length) { $("#derr").innerHTML = `<div class="alert bad"><ul>${errs.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></div>`; return; }
    dlg.close(); toast(`Đã xác nhận ${picked.length} mục`); reload();
  });
  dlg.showModal();
}

// Hộp hỏi lý do dùng chung cho các thao tác sửa sai: rút lại xác nhận, đính chính CT.
function reasonDlg(title, text, button, run) {
  dlg.innerHTML = `<form method="dialog" id="xf"><h2 style="margin-top:0">${title}</h2><p>${text}</p>
    <label for="xn">Lý do *</label><textarea id="xn" rows="3" minlength="3" maxlength="300" style="width:100%" required></textarea><div id="xerr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="xc">Huỷ</button><button class="danger" type="submit">${button}</button></div></form>`;
  $("#xc").addEventListener("click", () => dlg.close());
  $("#xf").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try { await run($("#xn").value.trim()); dlg.close(); reload(); } catch (e) { $("#xerr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  });
  dlg.showModal();
}

function groupDlg(r) {
  dlg.innerHTML = `<form method="dialog" id="gf"><h2 style="margin-top:0">Nhóm ưu tiên của <span class="mono">${esc(r.queue_no)}</span></h2>
    <p>${esc(r.customer_name || "")} xin nhóm <strong>${r.priority_group}</strong>. Căn cứ khách nêu: ${r.priority_basis ? esc(r.priority_basis) : "không nêu"}.</p>
    <p class="muted">Đối chiếu căn cứ với Phụ lục 05. Chưa xác nhận thì B1 xét yêu cầu như nhóm 3.</p>
    <label for="gv">Nhóm được tính</label><select id="gv">${[1, 2, 3, 4].map((g) => `<option ${g === r.priority_group ? "selected" : ""}>${g}</option>`).join("")}</select>
    <div id="gerr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="gc">Huỷ</button><button class="primary" type="submit">Xác nhận nhóm</button></div></form>`;
  $("#gc").addEventListener("click", () => dlg.close());
  $("#gf").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try { await api(`/v1/scheduling/requests/${r.id}/priority`, { method: "POST", body: { group: Number($("#gv").value) } }); dlg.close(); toast(`${r.queue_no}: tính nhóm ${$("#gv").value}`); reload(); }
    catch (e) { $("#gerr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  });
  dlg.showModal();
}

const ITEM_REASON = { BLOCK_TAKEN: "khối đã có chuyến", QUOTA: "khách đã đủ số khung tối đa trong tuần", FINAL_CHECK_FAILED: "không qua xác nhận cuối T − 3",
  INELIGIBLE: "hồ sơ chưa đủ", CORRIDOR_FULL: "hành lang đủ 2 chuyến", BLOCK_CLOSED: "khối chưa mở",
  STATION_DOWN: "mất trạm RIS", MISSION_MODE: "nhiệm vụ an ninh – quốc phòng", AREA_TAKEN: "trùng vùng bay khu vực",
  AIRCRAFT_BUSY: "phương tiện đã có chuyến khác cùng giờ", PILOT_BUSY: "người điều khiển đã có chuyến khác cùng giờ",
  AREA_FULL: "đủ chuyến khu vực", AIRSPACE_TAKEN: "vùng không tách biệt", SLOT_PASSED: "đã qua giờ" };
const slotText = (i) => `${dayStr(i.day)} ${new Date(i.starts_at).toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit" })}`;

function approveDlg(r) {
  const open = r.items.filter((i) => i.status === "requested");
  dlg.innerHTML = `<form method="dialog" id="apf"><h2 style="margin-top:0">Duyệt yêu cầu <span class="mono">${esc(r.queue_no)}</span></h2>
    <p>${esc(r.customer_name || "")} · <span class="mono">${esc(r.uas_id)}</span> · ${r.block_ids.map((b) => esc(blockLabel(b))).join(", ")} · nhóm ưu tiên ${r.effective_group}${r.effective_group !== r.priority_group ? ` (khách xin nhóm ${r.priority_group}, chưa xác nhận)` : ""} · hạng ${esc(r.customer_tier)}</p>
    <p>Khung sẽ xếp ngay: ${open.map((i) => esc(slotText(i))).join("; ")}.</p>
    ${r.rivals.length ? `<div class="alert warn"><strong>${r.rivals.length} yêu cầu khác đang chờ cùng khung.</strong> Duyệt yêu cầu này thì họ mất khung trùng.
      <ul>${r.rivals.map((x) => `<li><span class="mono">${esc(x.queue_no)}</span> · nhóm ${x.effective_group} · hạng ${esc(x.customer_tier)} · ${x.ahead ? "<strong>ưu tiên cao hơn yêu cầu này</strong>" : "ưu tiên thấp hơn"} · ${x.slots.map(esc).join("; ")}</li>`).join("")}</ul></div>` : ""}
    ${exemptNote(r)}
    ${r.insurance_due ? `<div class="alert warn">Chưa có bảo hiểm. Xếp được bây giờ, nhưng phải có bảo hiểm trước ${dayStr(r.insurance_due)}, nếu không khung bị huỷ ở lần xác nhận cuối.</div>` : ""}
    <p class="muted">B1 kiểm lại hồ sơ và giới hạn (1 chuyến mỗi khối, 2 chuyến toàn hành lang mỗi khung, nhiệm vụ, trạm RIS). Khung còn chỗ được xếp,
      tạo chuyến "đã xếp lịch" và báo khách; khung đã có người giữ thì "Không xếp được". Không đẩy lịch đã xếp của người khác.</p>
    <div id="aperr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="apc">Huỷ</button><button class="primary" id="apok" type="submit">Duyệt và xếp lịch</button></div></form>`;
  $("#apc").addEventListener("click", () => dlg.close());
  $("#apf").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("#apok").disabled = true;
    try {
      const x = await api(`/v1/scheduling/requests/${r.id}/approve`, { method: "POST" });
      const ok = x.items.filter((i) => i.status === "scheduled").length;
      const bad = x.items.filter((i) => i.status !== "scheduled" && open.some((o) => o.id === i.id));
      dlg.close();
      toast(`${x.queue_no}: xếp được ${ok} khung${bad.length ? `; không xếp được ${bad.map((i) => `${slotText(i)} (${ITEM_REASON[i.last_reason] || i.last_reason})`).join(", ")}` : ""}`);
      reload();
    } catch (e) { $("#aperr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; $("#apok").disabled = false; }
  });
  dlg.showModal();
}

function rejectReqDlg(r) {
  dlg.innerHTML = `<form method="dialog" id="rqf"><h2 style="margin-top:0">Từ chối yêu cầu <span class="mono">${esc(r.queue_no)}</span></h2>
    <p>${esc(r.customer_name || "")} · <span class="mono">${esc(r.uas_id)}</span>. Mọi khung chưa bay của yêu cầu bị huỷ, kể cả chuyến đã xếp; khách nhận thông báo kèm lý do.</p>
    <label for="rqn">Lý do (khách đọc được) *</label><textarea id="rqn" rows="3" minlength="5" maxlength="300" style="width:100%" required></textarea>
    <div id="rqerr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="rqc">Huỷ</button><button class="danger" id="rqok" type="submit">Từ chối yêu cầu</button></div></form>`;
  $("#rqc").addEventListener("click", () => dlg.close());
  $("#rqf").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const note = $("#rqn").value.trim();
    if (note.length < 5) { $("#rqerr").innerHTML = `<div class="alert bad">Ghi lý do (ít nhất 5 ký tự).</div>`; return; }
    try { await api(`/v1/scheduling/requests/${r.id}/reject`, { method: "POST", body: { note } }); dlg.close(); toast(`Đã từ chối ${r.queue_no}`); reload(); }
    catch (e) { $("#rqerr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  });
  dlg.showModal();
}

function docTable(docs, withCustomer) {
  if (!docs.length) return `<p class="muted">Không có giấy tờ nào.</p>`;
  return `<table class="acts"><tr>${withCustomer ? "<th>Khách hàng</th>" : ""}<th>Loại</th><th>Của</th><th>Số</th><th>Hiệu lực</th><th>Tệp</th><th>Nộp lúc</th><th>Trạng thái</th><th></th></tr>
    ${docs.map((d) => `<tr>${withCustomer ? `<td>${esc(d.customer_name || "")}</td>` : ""}<td>${esc(DOC_KINDS[d.kind] || d.kind)}${d.scope ? `<br><small class="muted">có phạm vi bay</small>` : ""}</td>
      <td>${esc(OWNER[d.owner_type])}: ${esc(d.owner_label || "")}</td><td class="mono">${esc(d.number)}</td>
      <td>${day(d.valid_from)} – ${day(d.valid_to)}</td><td>${d.file_ref ? `<span class="mono">${esc(d.file_ref)}</span>` : "—"}</td><td>${when(d.created_at)}</td>
      <td>${badge(d.status)}${d.note ? `<br><small class="muted">${esc(d.note)}</small>` : ""}${d.verified_via === "I-02" ? `<br><small class="muted">qua I-02</small>` : ""}</td>
      <td>${head && d.status === "submitted" ? `<div class="row"><button class="primary" data-doc="${d.id}">Xem và xác nhận…</button></div>` : ""}${head && !withCustomer && d.status === "verified" ? `<button class="danger" data-undoc="${d.id}">Rút lại xác nhận…</button>` : ""}</td></tr>`).join("")}</table>`;
}

function deviceButtons(a) {
  if (!head || !a.flight_mgmt_device_id) return "";
  if (a.flight_mgmt_device_verified) return `<button class="danger" data-undev="${a.id}" data-devid="${esc(a.flight_mgmt_device_id)}">Rút xác nhận thiết bị…</button>`;
  return `<div class="row"><button class="primary" data-dev="${a.id}" data-uas="${esc(a.uas_id)}" data-devid="${esc(a.flight_mgmt_device_id)}">Xác nhận thiết bị…</button>
    ${a.vn_registration_no ? `<button data-i02="${a.id}">Tra I-02</button>` : ""}</div>`;
}

function wireDocs(docs) {
  $("#pane").querySelectorAll("[data-doc]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); docDlg(docs.find((d) => d.id === b.dataset.doc)); }));
  $("#pane").querySelectorAll("[data-undoc]").forEach((b) => b.addEventListener("click", () => {
    const d = docs.find((x) => x.id === b.dataset.undoc);
    reasonDlg(`Rút lại xác nhận: ${esc(DOC_KINDS[d.kind] || d.kind)} số ${esc(d.number)}`, "Giấy tờ thành Bị từ chối và không còn được tính. Khách nhận lý do; chuyến đã xếp nay thiếu hồ sơ hiện ở đầu thẻ Việc cần làm.", "Rút lại xác nhận",
      (note) => api(`/v1/registry/documents/${d.id}/verify`, { method: "POST", body: { decision: "rejected", note } }));
  }));
}

function wireDevices() {
  $("#pane").querySelectorAll("[data-dev]").forEach((b) => b.addEventListener("click", async (ev) => {
    ev.stopPropagation();
    if (!window.confirm(`Xác nhận thiết bị quản lý hoạt động bay ${b.dataset.devid} lắp trên ${b.dataset.uas}?\nChỉ xác nhận khi đã đối chiếu thiết bị thật hoặc giấy tờ của thiết bị.`)) return;
    try { await api(`/v1/registry/aircraft/${b.dataset.dev}/verify-device`, { method: "POST" }); toast("Đã xác nhận thiết bị"); reload(); } catch (e) { toast(e.message); }
  }));
  $("#pane").querySelectorAll("[data-undev]").forEach((b) => b.addEventListener("click", () => reasonDlg(`Rút xác nhận thiết bị ${esc(b.dataset.devid)}`,
    "Phương tiện thành thiếu thiết bị quản lý hoạt động bay; khách nhận lý do.", "Rút xác nhận",
    (note) => api(`/v1/registry/aircraft/${b.dataset.undev}/unverify-device`, { method: "POST", body: { note } }))));
  $("#pane").querySelectorAll("[data-i02]").forEach((b) => b.addEventListener("click", async (ev) => {
    ev.stopPropagation();
    try {
      const r = await api(`/v1/registry/aircraft/${b.dataset.i02}/verify-registration`, { method: "POST" });
      toast(r.verified ? `I-02 khớp: đã tạo giấy chứng nhận đăng ký${r.flight_mgmt_device_verified ? ", thiết bị đã xác nhận" : ""}` : `I-02 không khớp: ${r.problems.join("; ")}`);
      reload();
    } catch (e) { toast(e.message); }
  }));
}

function docDlg(d) {
  const permit = ["flight_permit", "test_permit"].includes(d.kind);
  dlg.innerHTML = `<form method="dialog" id="vf">
    <h2 style="margin-top:0">${esc(DOC_KINDS[d.kind] || d.kind)} số <span class="mono">${esc(d.number)}</span></h2>
    <div class="grid2">
      <div><label>Khách hàng</label>${esc(d.customer_name || "")}</div><div><label>Của</label>${esc(OWNER[d.owner_type])}: ${esc(d.owner_label || "")}</div>
      <div><label>Hiệu lực</label>${day(d.valid_from)} – ${day(d.valid_to)}</div><div><label>Tệp đính kèm</label>${d.file_ref ? `<span class="mono">${esc(d.file_ref)}</span>` : "không có"}</div>
    </div>
    <p class="muted">Đối chiếu với bản giấy hoặc bản điện tử khách gửi: số, ngày hiệu lực, chủ giấy tờ. Sai thì từ chối và ghi lý do để khách nộp lại.</p>
    ${permit ? `<label for="vs">Phạm vi được phép bay (GeoJSON, bỏ trống nếu giấy phép chỉ dùng cho hành lang)</label>
      <textarea id="vs" rows="6" style="width:100%" class="mono">${d.scope ? esc(JSON.stringify(d.scope, null, 1)) : ""}</textarea>
      <p class="muted" style="margin-top:2px">Dạng {"area": Polygon, "floor_m": 0, "ceiling_m": 120, "hours": ["06:00","17:00"]}. Bay khu vực ngoài hành lang phải nằm trong phạm vi này.</p>` : ""}
    <label for="vn">Ghi chú (khách đọc được; bắt buộc khi từ chối)</label><textarea id="vn" rows="2" maxlength="500" style="width:100%"></textarea>
    <div id="verr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="vc">Đóng</button>
      <button type="button" class="danger" id="vr">Từ chối</button><button type="button" class="primary" id="vok">Xác nhận đúng</button></div>
  </form>`;
  const send = async (decision) => {
    const note = $("#vn").value.trim();
    if (decision === "rejected" && note.length < 3) { $("#verr").innerHTML = `<div class="alert bad">Ghi lý do từ chối.</div>`; return; }
    const body = { decision };
    if (note) body.note = note;
    if (permit && decision === "verified" && $("#vs").value.trim()) {
      try { body.scope = JSON.parse($("#vs").value); } catch { $("#verr").innerHTML = `<div class="alert bad">Phạm vi không phải JSON hợp lệ.</div>`; return; }
    }
    try { await api(`/v1/registry/documents/${d.id}/verify`, { method: "POST", body }); dlg.close(); toast(decision === "verified" ? "Đã xác nhận" : "Đã từ chối"); reload(); }
    catch (e) { $("#verr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  };
  $("#vc").addEventListener("click", () => dlg.close());
  $("#vok").addEventListener("click", () => send("verified"));
  $("#vr").addEventListener("click", () => send("rejected"));
  dlg.showModal();
}

// ---------- Khách hàng ----------
async function customers(id) {
  if (id) return customerDetail(id);
  const items = (await api("/v1/registry/customers")).items;
  $("#pane").innerHTML = `<div class="card">
    ${head ? `<p><button class="primary" id="newc">Lập hồ sơ khách hàng…</button>
      <span class="muted">Tổ chức và tài khoản của khách do Kỹ sư CNTT tạo trước (màn hình Tài khoản).</span></p>` : ""}
    ${items.length ? `<table class="acts"><tr><th>Khách hàng</th><th>Loại</th><th>Hạng</th><th>Mã định danh thống nhất</th><th>Phương tiện</th><th>Người điều khiển</th><th>Giấy tờ chờ</th><th>Trạng thái</th></tr>
      ${items.map((c) => `<tr class="link" data-id="${c.id}"><td><strong>${esc(c.name)}</strong></td><td>${c.kind === "training" ? "Đào tạo" : "Nhà khai thác"}</td>
        <td>${esc(c.tier)}</td><td class="mono">${esc(c.unified_id || "—")}</td><td>${c.aircraft}</td><td>${c.pilots}</td>
        <td>${c.documents_pending ? `<span class="badge warn">${c.documents_pending}</span>` : "0"}</td><td>${badge(c.status)}</td></tr>`).join("")}</table>`
      : `<p class="muted">Chưa có hồ sơ khách hàng.</p>`}</div>`;
  $("#pane").querySelectorAll("tr.link").forEach((tr) => tr.addEventListener("click", () => { location.hash = `#/customers/${tr.dataset.id}`; }));
  $("#newc")?.addEventListener("click", () => newCustomerDlg(items));
}

async function newCustomerDlg(existing) {
  const used = new Set(existing.map((c) => c.org_id));
  const orgs = (await api("/v1/organizations?kind=customer")).items.filter((o) => !used.has(o.id));
  dlg.innerHTML = `<form method="dialog" id="cf"><h2 style="margin-top:0">Lập hồ sơ khách hàng</h2>
    ${orgs.length ? "" : `<div class="alert warn">Mọi tổ chức khách hàng đã có hồ sơ. Nhờ Kỹ sư CNTT duyệt tài khoản và tạo tổ chức cho khách mới trước.</div>`}
    <div class="grid2">
      <div><label for="co">Tổ chức</label><select id="co" required>${orgs.map((o) => `<option value="${o.id}">${esc(o.name)}</option>`).join("")}</select></div>
      <div><label for="cn">Tên khách hàng</label><input id="cn" maxlength="200" required value="${esc(orgs[0]?.name || "")}"></div>
      <div><label for="cu">Mã định danh thống nhất (nếu có)</label><input id="cu" maxlength="64"></div>
      <div><label for="ct">Hạng (xét khi trùng khung)</label><select id="ct"><option>A</option><option>B</option><option selected>C</option></select></div>
      <div><label for="ck">Loại</label><select id="ck"><option value="operator">Nhà khai thác bay</option><option value="training">Bộ phận đào tạo</option></select></div>
    </div><div id="cerr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="cc">Huỷ</button><button class="primary" type="submit" ${orgs.length ? "" : "disabled"}>Lập hồ sơ</button></div></form>`;
  $("#co").addEventListener("change", () => { $("#cn").value = orgs.find((o) => o.id === $("#co").value)?.name || ""; });
  $("#cc").addEventListener("click", () => dlg.close());
  $("#cf").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const body = { org_id: $("#co").value, name: $("#cn").value.trim(), tier: $("#ct").value, kind: $("#ck").value };
    if ($("#cu").value.trim()) body.unified_id = $("#cu").value.trim();
    try { const c = await api("/v1/registry/customers", { method: "POST", body }); dlg.close(); toast("Đã lập hồ sơ"); location.hash = `#/customers/${c.id}`; }
    catch (e) { $("#cerr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  });
  dlg.showModal();
}

async function customerDetail(id) {
  const q = `customer_id=${id}`;
  const [all, ac, pi, docs, rq] = await Promise.all([api("/v1/registry/customers"), api(`/v1/registry/aircraft?${q}`),
    api(`/v1/registry/pilots?${q}`), api(`/v1/registry/documents?${q}`),
    api(`/v1/scheduling/requests?${q}&status=provisional,queued,partial,scheduled&with_missing=true`)]);
  const flying = rq.items.map((r) => ({ ...r, left: r.items.filter((i) => ["requested", "scheduled"].includes(i.status) && new Date(i.ends_at) > new Date()) })).filter((r) => r.left.length);
  const c = all.items.find((x) => x.id === id);
  if (!c) throw new Error("không có hồ sơ khách hàng này");
  const label = (d) => d.owner_type === "aircraft" ? ac.items.find((a) => a.id === d.owner_id)?.uas_id
    : d.owner_type === "pilot" ? pi.items.find((p) => p.id === d.owner_id)?.full_name : c.name;
  const docItems = docs.items.map((d) => ({ ...d, owner_label: label(d), customer_name: c.name })).reverse();
  const cts = await Promise.all(ac.items.map((a) => api(`/v1/registry/aircraft/${a.id}/conformance`)));
  $("#pane").innerHTML = `<p><a href="#/customers">← Danh sách khách hàng</a></p>
    <div class="card"><h2 style="margin-top:0">${esc(c.name)} ${badge(c.status)}</h2>
      <div class="grid2"><div><label>Loại</label>${c.kind === "training" ? "Bộ phận đào tạo" : "Nhà khai thác bay"}</div>
        <div><label>Mã định danh thống nhất</label><span class="mono">${esc(c.unified_id || "—")}</span></div>
        <div><label for="tier">Hạng</label>${head ? `<select id="tier">${["A", "B", "C"].map((t) => `<option ${t === c.tier ? "selected" : ""}>${t}</option>`).join("")}</select>` : esc(c.tier)}</div>
        ${c.status_note ? `<div><label>Lý do tạm ngừng</label>${esc(c.status_note)}</div>` : ""}
        <div><label>Trạng thái</label>${head ? `<button id="sus" class="${c.status === "active" ? "danger" : ""}">${c.status === "active" ? "Tạm ngừng khách hàng…" : "Cho hoạt động lại"}</button>` : badge(c.status)}</div></div></div>
    <div class="card"><h2 style="margin-top:0">Phương tiện bay</h2>
      ${ac.items.length ? `<table class="acts"><tr><th>UAS ID</th><th>Số đăng ký VN</th><th>Mẫu · MTOW</th><th>Cấu hình</th><th>Thiết bị quản lý hoạt động bay</th><th>CT-1…8 còn hiệu lực</th><th></th></tr>
        ${ac.items.map((a, i) => { const ok = ctValid(a, cts[i].items);
          return `<tr><td class="mono">${esc(a.uas_id)}${a.retired ? `<br><span class="badge bad">khách ngừng dùng</span>` : ""}</td><td class="mono">${esc(a.vn_registration_no || "—")}</td><td>${esc(a.model || "")} · ${a.mtow_kg} kg${a.in_testing ? "<br><small class=muted>đang thử nghiệm</small>" : "<br><small class=muted>khách khai không thử nghiệm</small>"}</td>
          <td class="mono">${esc(a.config_ref)}</td><td class="mono">${esc(a.flight_mgmt_device_id || "—")} ${a.flight_mgmt_device_id ? badge(a.flight_mgmt_device_verified ? "verified" : "submitted") : ""}</td>
          <td><a href="#/ct/${a.id}">${ok.length}/8</a>${ok.length < 8 ? ` <span class="badge warn">thiếu</span>` : ` <span class="badge ok">đủ</span>`}${ok.length ? `<br><small class="muted">hết hạn sớm nhất ${day(ok.map((r) => r.valid_until).sort()[0])}</small>` : ""}</td><td>${deviceButtons(a)}</td></tr>`; }).join("")}</table>`
        : `<p class="muted">Khách chưa khai phương tiện (khách tự khai trên Cổng).</p>`}</div>
    <div class="card"><h2 style="margin-top:0">Người điều khiển</h2>
      ${pi.items.length ? `<ul>${pi.items.map((p) => `<li>${esc(p.full_name)}${p.unified_id ? ` <span class="muted mono">${esc(p.unified_id)}</span>` : ""}</li>`).join("")}</ul>` : `<p class="muted">Chưa khai.</p>`}</div>
    <div class="card"><h2 style="margin-top:0">Yêu cầu bay chưa bay xong</h2>
      ${flying.length ? `<table class="acts"><tr><th>Số thứ tự</th><th>Phương tiện</th><th>Khung còn lại</th><th>Khối</th><th>Trạng thái</th>${head ? "<th></th>" : ""}</tr>
        ${flying.map((r) => `<tr><td class="mono">${esc(r.queue_no)}</td><td class="mono">${esc(r.uas_id)}</td><td>${r.left.map((i) => esc(slotText(i))).join("<br>")}</td><td>${r.block_ids.map((b) => esc(blockLabel(b))).join(", ")}</td>
          <td>${reqBadge(r)}</td>${head ? `<td><button class="danger" data-rejectreq="${r.id}">${r.left.some((i) => i.status === "scheduled") ? "Huỷ lịch…" : "Từ chối…"}</button></td>` : ""}</tr>`).join("")}</table>` : `<p class="muted">Không có.</p>`}</div>
    <div class="card"><h2 style="margin-top:0">Giấy tờ</h2>${docTable(docItems, false)}</div>`;
  $("#pane").querySelectorAll("[data-rejectreq]").forEach((b) => b.addEventListener("click", () => rejectReqDlg(flying.find((r) => r.id === b.dataset.rejectreq))));
  wireDocs(docItems); wireDevices();
  $("#tier")?.addEventListener("change", async (ev) => {
    try { await api(`/v1/registry/customers/${id}`, { method: "PATCH", body: { tier: ev.target.value } }); toast("Đã đổi hạng"); } catch (e) { toast(e.message); reload(); }
  });
  $("#sus")?.addEventListener("click", async () => {
    if (c.status === "active") return suspendDlg(c);
    try { await api(`/v1/registry/customers/${id}`, { method: "PATCH", body: { status: "active" } }); toast("Đã cho hoạt động lại, đã báo khách"); reload(); } catch (e) { toast(e.message); }
  });
}

function suspendDlg(c) {
  dlg.innerHTML = `<form method="dialog" id="sf"><h2 style="margin-top:0">Tạm ngừng ${esc(c.name)}</h2>
    <p>Khách không nộp được yêu cầu bay và giấy tờ mới. Chuyến đã xếp vẫn giữ lịch nhưng không được cho phép cất cánh; các chuyến đó hiện ở đầu thẻ Việc cần làm. Khách nhận thông báo kèm lý do.</p>
    <label for="sn">Lý do (khách đọc được) *</label><textarea id="sn" rows="3" minlength="5" maxlength="300" style="width:100%" required></textarea>
    <div id="serr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="sc">Huỷ</button><button class="danger" type="submit">Tạm ngừng</button></div></form>`;
  $("#sc").addEventListener("click", () => dlg.close());
  $("#sf").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try { await api(`/v1/registry/customers/${c.id}`, { method: "PATCH", body: { status: "suspended", status_note: $("#sn").value.trim() } }); dlg.close(); toast("Đã tạm ngừng, đã báo khách"); reload(); }
    catch (e) { $("#serr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  });
  dlg.showModal();
}

// ---------- Cài đặt xếp lịch ----------
async function settings() {
  const p = await api("/v1/scheduling/params");
  const week = p.slot_starts.length * 5, max = week - 1, days = [...p.holidays].sort();
  const pct = (n) => `${Math.round(100 * n / week)}% của ${week} khung một tuần làm việc`;
  $("#pane").innerHTML = `
    <form class="card" id="qf"><h2 style="margin-top:0">Số khung tối đa mỗi khách</h2>
      <p class="muted">Tính cho mỗi khách, trên một khối, trong một tuần (thứ Hai đến Chủ nhật), gộp mọi yêu cầu đang chờ và đã xếp. Ước tính nhiều khách tham gia thì hạ xuống,
        ít khách thì nâng lên. Không khách nào giữ được cả tuần, nên mức cao nhất là ${max}. Đổi mức không huỷ khung đã xếp.</p>
      <div class="inline"><input id="qv" type="number" min="1" max="${max}" step="1" value="${p.max_slots_per_customer_week}" style="width:110px" required ${head ? "" : "disabled"} aria-label="Số khung tối đa mỗi khách mỗi tuần trên một khối">
        <span id="qp">${pct(p.max_slots_per_customer_week)}</span>${head ? `<button class="primary">Lưu</button>` : ""}</div><div id="qerr"></div></form>
    <div class="card"><h2 style="margin-top:0">Ngày nghỉ</h2>
      <p class="muted">Ngày nghỉ không tính là ngày làm việc: không có kỳ xếp lịch 16:00, và không tính vào hạn 3 ngày làm việc. Khách vẫn đặt được khung vào ngày nghỉ, như thứ Bảy và Chủ nhật.</p>
      ${days.length ? `<ul>${days.map((d) => `<li>${dayStr(d)} ${head ? `<button data-delday="${d}">Bỏ</button>` : ""}</li>`).join("")}</ul>` : `<p><span class="badge warn">Chưa nhập ngày nghỉ nào</span> Tết và ngày lễ đang được tính như ngày làm việc.</p>`}
      ${head ? `<form class="inline" id="hf"><label for="h1">Từ ngày</label><input id="h1" type="date" required style="width:auto"><label for="h2">đến hết ngày</label><input id="h2" type="date" style="width:auto"><button class="primary">Thêm</button></form>` : ""}<div id="herr"></div></div>`;
  const save = async (key, value, box) => {
    try { await api(`/v1/scheduling/params/${key}`, { method: "PUT", body: { value } }); toast("Đã lưu"); reload(); }
    catch (e) { $(box).innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  };
  $("#qv").addEventListener("input", () => { $("#qp").textContent = pct(Number($("#qv").value) || 0); });
  $("#qf").addEventListener("submit", (ev) => { ev.preventDefault(); save("max_slots_per_customer_week", Number($("#qv").value), "#qerr"); });
  $("#pane").querySelectorAll("[data-delday]").forEach((b) => b.addEventListener("click", () => save("holidays", days.filter((d) => d !== b.dataset.delday), "#herr")));
  $("#hf")?.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const a = $("#h1").value, z = $("#h2").value || a, add = [];
    if (z < a) { $("#herr").innerHTML = `<div class="alert bad">Ngày kết thúc phải sau ngày bắt đầu.</div>`; return; }
    for (let d = new Date(`${a}T00:00:00Z`); d.toISOString().slice(0, 10) <= z && add.length < 31; d.setUTCDate(d.getUTCDate() + 1)) add.push(d.toISOString().slice(0, 10));
    save("holidays", [...new Set([...days, ...add])].sort(), "#herr");
  });
}

// ---------- CT-1…8 ----------
function ctValid(a, results) {
  const latest = {};
  for (const r of results) latest[r.test] ||= r;  // máy chủ trả mới nhất trước, đúng thứ tự kiểm hồ sơ
  return CT.map((t) => latest[t]).filter((r) => r && r.passed && new Date(r.valid_until) > new Date() && r.config_ref === a.config_ref);
}

async function ct(aid) {
  const [ac, cs] = await Promise.all([api("/v1/registry/aircraft"), api("/v1/registry/customers")]);
  const cname = (id) => cs.items.find((c) => c.id === id)?.name || "";
  const a = ac.items.find((x) => x.id === aid);
  $("#pane").innerHTML = `<div class="card">
      <label for="pick">Phương tiện</label><select id="pick"><option value="">— chọn phương tiện —</option>
        ${ac.items.filter((x) => !x.retired || x.id === aid).map((x) => `<option value="${x.id}" ${x.id === aid ? "selected" : ""}>${esc(x.uas_id)} · ${esc(x.model || "")} · ${esc(cname(x.customer_id))}</option>`).join("")}</select>
      <p class="muted">Kết quả có hiệu lực 12 tháng, và hết hiệu lực khi khách đổi cấu hình (phần mềm bay tự động, vô tuyến). Phiên kiểm tra chính thức
        do Kỹ thuật viên mở (<span class="mono">POST /v1/ct-sessions</span>, official) tự ghi kết quả; màn hình này để ghi tay kết quả đo ngoài hiện trường.</p></div>
    <div id="ctbox"></div>`;
  $("#pick").addEventListener("change", (ev) => { location.hash = ev.target.value ? `#/ct/${ev.target.value}` : "#/ct"; });
  if (a) await ctAircraft(a, cname(a.customer_id));
}

async function ctAircraft(a, cname) {
  const all = (await api(`/v1/registry/aircraft/${a.id}/conformance?include_voided=true`)).items, res = all.filter((r) => !r.voided_at), canWrite = tech || head;
  const latest = {};
  for (const r of res) latest[r.test] ||= r;
  const now = new Date(), local = new Date(now.getTime() + 7 * 3600000).toISOString().slice(0, 16);
  $("#ctbox").innerHTML = `<div class="card"><h2 style="margin-top:0"><span class="mono">${esc(a.uas_id)}</span> · ${esc(cname)}</h2>
      <p>Cấu hình hiện tại: <span class="mono">${esc(a.config_ref || "—")}</span></p>
      <table class="acts"><tr><th>Bài</th><th>Lần gần nhất</th><th>Kết quả</th><th>Hiệu lực đến</th><th>Cấu hình lúc thử</th><th>Biên bản</th></tr>
      ${CT.map((t) => { const r = latest[t];
        if (!r) return `<tr><td>${t}</td><td colspan="5"><span class="badge warn">Chưa có kết quả</span></td></tr>`;
        const stale = r.config_ref !== a.config_ref, expired = new Date(r.valid_until) < now;
        return `<tr><td>${t}</td><td>${when(r.tested_at)}</td><td>${r.passed ? `<span class="badge ok">Đạt</span>` : `<span class="badge bad">Không đạt</span>`}</td>
          <td>${day(r.valid_until)}${expired ? ` <span class="badge bad">hết hạn</span>` : ""}</td>
          <td class="mono">${esc(r.config_ref)}${stale ? ` <span class="badge bad">đã đổi cấu hình</span>` : ""}</td><td>${esc(r.report_ref || "")}${r.measured?.note ? `<br><small class="muted">${esc(r.measured.note)}</small>` : ""}</td></tr>`; }).join("")}
      </table>
      ${all.length ? `<details style="margin-top:10px"><summary>Mọi lần ghi (${all.length})</summary><table class="acts"><tr><th>Bài</th><th>Thời điểm thử</th><th>Ghi lúc</th><th>Kết quả</th><th>Biên bản</th><th></th></tr>
        ${all.map((r) => `<tr><td>${esc(r.test)}</td><td>${when(r.tested_at)}</td><td>${when(r.created_at)}</td><td>${r.passed ? "Đạt" : "Không đạt"}</td><td>${esc(r.report_ref || "")}</td>
          <td>${r.voided_at ? `<span class="badge">đã đính chính</span><br><small class="muted">${esc(r.void_note || "")}</small>` : canWrite ? `<button data-void="${r.id}">Ghi nhầm…</button>` : ""}</td></tr>`).join("")}</table></details>` : ""}</div>
    ${canWrite ? `<form class="card" id="rf"><h2 style="margin-top:0">Ghi kết quả</h2>
      <div class="grid2">
        <div><label for="rw">Thời điểm thử</label><input id="rw" type="datetime-local" value="${local}" max="${local}" required></div>
        <div><label for="rr">Số biên bản *</label><input id="rr" minlength="3" maxlength="300" placeholder="BB-CT-…" required></div>
      </div>
      <p style="margin:10px 0 4px">Kết quả các bài trong biên bản này <button type="button" id="rall">Đạt cả 8 bài</button></p>
      <table class="ctgrid"><tr><th>Bài</th>${CT.map((t) => `<th>${t}</th>`).join("")}</tr>
        ${[["1", "Đạt"], ["0", "Không đạt"], ["", "Không ghi"]].map(([v, t]) => `<tr><td>${t}</td>${CT.map((c) => `<td><input type="radio" name="${c}" value="${v}" aria-label="${c} ${t}" ${v === "" ? "checked" : ""}></td>`).join("")}</tr>`).join("")}</table>
      <label for="rn" style="margin-top:10px">Số đo, ghi chú</label><textarea id="rn" rows="2" style="width:100%" maxlength="2000"></textarea>
      <div id="rerr"></div><p><button class="primary" type="submit">Ghi kết quả</button></p></form>` : ""}`;
  $("#ctbox").querySelectorAll("[data-void]").forEach((b) => b.addEventListener("click", () => { const r = all.find((x) => x.id === b.dataset.void);
    reasonDlg(`Đính chính ${esc(r.test)} ngày ${day(r.tested_at)}`, "Lần ghi này không còn được tính, vẫn giữ trong lịch sử. Hồ sơ tính theo lần ghi trước đó, nếu có. Ghi lại kết quả đúng ở biểu mẫu bên dưới.", "Đánh dấu ghi nhầm",
      (note) => api(`/v1/registry/conformance/${r.id}/void`, { method: "POST", body: { note } })); }));
  $("#rall")?.addEventListener("click", () => CT.forEach((t) => { $("#rf")[t].value = "1"; }));
  $("#rf")?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const results = CT.filter((t) => ev.target[t].value !== "").map((t) => ({ test: t, passed: ev.target[t].value === "1" }));
    if (!results.length) { $("#rerr").innerHTML = `<div class="alert warn">Chọn Đạt hoặc Không đạt cho ít nhất một bài.</div>`; return; }
    const body = { results, report_ref: $("#rr").value.trim(), tested_at: new Date(`${$("#rw").value}:00+07:00`).toISOString() };
    if ($("#rn").value.trim()) body.measured = { note: $("#rn").value.trim() };
    try { await api(`/v1/registry/aircraft/${a.id}/conformance/batch`, { method: "POST", body }); toast(`Đã ghi ${results.map((x) => x.test).join(", ")}`); ctAircraft(a, cname); }
    catch (e) { $("#rerr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  });
}

async function start() {
  if (!(await init())) {
    main.innerHTML = `<div class="login card"><h1>Hồ sơ khách hàng</h1><button class="primary" id="lg">Đăng nhập</button><p><a href="/">Chọn vai trò khác</a></p></div>`;
    $("#lg").addEventListener("click", login);
    return;
  }
  me = await api("/v1/me");
  shareMe(me);
  $("#who").innerHTML = `<span>${esc(me.display_name)}</span><button id="lo">Đăng xuất</button>`;
  $("#lo").addEventListener("click", logout);
  head = me.roles.includes("corridor_head");
  tech = me.roles.includes("flight_test_technician");
  const staff = ["corridor_head", "duty_safety_officer", "radio_network_engineer", "it_engineer", "flight_test_technician",
    "regulator", "low_altitude_coordination", "auditor"];
  if (!me.roles.some((r) => staff.includes(r))) { main.innerHTML = `<div class="alert bad">Màn hình này dành cho cán bộ. Khách hàng dùng Cổng khách hàng.</div>`; return; }
  vietnameseHints();
  window.addEventListener("hashchange", route);
  setInterval(poll, 30000);
  await route();
}

start().catch((e) => { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; });
