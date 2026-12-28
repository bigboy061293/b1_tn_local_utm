// Xin cấp tài khoản B1 (F-12). Người dùng đã đăng nhập ở bên cấp danh tính nhưng chưa có tài khoản B1 gửi yêu cầu ở đây;
// kỹ sư công nghệ thông tin duyệt ở /ops/accounts. Gửi yêu cầu không tự cho quyền gì.
import { accessToken, init, login, logout } from "./auth.js";
import { REG_STATUS, ROLES, roleName } from "./roles.js";

const $ = (s, el = document) => el.querySelector(s);
const main = $("#main");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const when = (t) => t ? new Date(t).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false }) : "";
const toast = (m) => { const d = document.createElement("div"); d.textContent = m; $("#toast").append(d); setTimeout(() => d.remove(), 6000); };
const badge = (s) => { const [t, c] = REG_STATUS[s] || [s, ""]; return `<span class="badge ${c}">${esc(t)}</span>`; };

async function call(path, opts = {}) {
  const tok = await accessToken();
  if (!tok) { await login(); throw new Error("cần đăng nhập"); }
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
                                body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => null);
  const d = data?.detail;
  return { ok: r.ok, status: r.status, data,
           error: Array.isArray(d) ? d.map((x) => `${x.loc?.slice(-1)[0]}: ${x.msg}`).join("; ") : d || `lỗi ${r.status}` };
}

const GROUPS = { staff: "Cán bộ hành lang", customer: "Khách hàng", oversight: "Cơ quan quản lý, kiểm toán" };

function form() {
  const opts = Object.entries(GROUPS).map(([g, gname]) => `<fieldset class="roles"><legend>${gname}</legend>
    ${Object.entries(ROLES).filter(([, [, grp]]) => grp === g)
      .map(([k, [name]]) => `<label><input type="checkbox" name="role" value="${k}"> ${esc(name)}</label>`).join("")}</fieldset>`).join("");
  return `<form id="reg" class="card" novalidate>
    <h2 style="margin-top:0">Gửi yêu cầu cấp tài khoản</h2>
    <p class="muted">Kỹ sư công nghệ thông tin của hành lang xem yêu cầu, quyết định vai trò được cấp (có thể khác vai trò bạn chọn)
      rồi duyệt hoặc từ chối. Tài khoản khách hàng có hạn theo đợt thử.</p>
    <div class="grid2">
      <div><label for="dn">Họ và tên *</label><input id="dn" name="display_name" required minlength="2" maxlength="200" autocomplete="name"></div>
      <div><label for="org">Đơn vị công tác *</label><input id="org" name="org_note" required maxlength="200" placeholder="Tên công ty, cơ quan"></div>
      <div><label for="em">Thư điện tử</label><input id="em" name="email" type="email" maxlength="254" autocomplete="email"></div>
      <div><label for="ph">Điện thoại</label><input id="ph" name="phone" type="tel" maxlength="30" autocomplete="tel" placeholder="+84 …"></div>
    </div>
    <h3>Vai trò xin cấp *</h3>${opts}
    <label for="why">Công việc cần làm trên B1 *</label>
    <textarea id="why" name="reason" rows="3" required minlength="10" maxlength="2000" style="width:100%"
      placeholder="Ví dụ: nhà khai thác bay thử phương tiện XYZ trong đợt thử tháng 1"></textarea>
    <p class="muted" style="font-size:13px">Thư điện tử và điện thoại chỉ kỹ sư công nghệ thông tin xem, dùng để liên hệ khi duyệt.</p>
    <div id="err"></div>
    <button class="primary" id="send" type="submit">Gửi yêu cầu</button>
  </form>`;
}

function history(items) {
  if (!items.length) return "";
  return `<div class="card"><h2 style="margin-top:0">Yêu cầu đã gửi</h2><table>
    <tr><th>Gửi lúc</th><th>Vai trò xin</th><th>Trạng thái</th><th>Ghi chú của người duyệt</th><th></th></tr>
    ${items.map((r) => `<tr><td>${when(r.created_at)}</td><td>${r.requested_roles.map((x) => esc(roleName(x))).join("<br>")}</td>
      <td>${badge(r.status)}</td><td>${esc(r.decision_note || "")}</td>
      <td>${r.status === "pending" ? `<button class="danger" data-withdraw="${r.id}">Rút yêu cầu</button>` : ""}</td></tr>`).join("")}
  </table></div>`;
}

async function show() {
  const me = await call("/v1/me");
  if (me.ok) {
    main.innerHTML = `<div class="card"><h1>Bạn đã có tài khoản B1</h1>
      <p>${esc(me.data.display_name)} · ${me.data.roles.map((x) => esc(roleName(x))).join(", ") || "chưa có vai trò"}</p>
      <p>Cần thêm hoặc bớt vai trò, liên hệ kỹ sư công nghệ thông tin của hành lang.</p>
      <p class="inline"><a href="/portal/">Cổng khách hàng</a><a href="/ops/">Trang vận hành</a></p></div>`;
    return;
  }
  if (me.status === 403 && !/chưa được cấp/.test(me.error)) {
    main.innerHTML = `<div class="alert bad">${esc(me.error)}. Liên hệ kỹ sư công nghệ thông tin của hành lang.</div>`;
    return;
  }
  if (!me.ok && me.status !== 403) throw new Error(me.error);
  const mine = await call("/v1/registrations/mine");
  if (!mine.ok) throw new Error(mine.error);
  const items = mine.data.items, pending = items.find((r) => r.status === "pending");
  main.innerHTML = `<h1>Đăng ký tài khoản B1</h1>
    ${pending ? `<div class="alert warn">Yêu cầu gửi lúc ${when(pending.created_at)} đang chờ duyệt. Khi được duyệt, đăng nhập lại để vào B1.</div>`
      : `<div class="alert warn">Bạn đã đăng nhập nhưng chưa có tài khoản B1. Gửi yêu cầu dưới đây.</div>${form()}`}
    ${history(items)}`;
  $("#reg")?.addEventListener("submit", submit);
  $("#reg")?.addEventListener("input", () => { $("#err").innerHTML = ""; });
  main.querySelectorAll("[data-withdraw]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Rút yêu cầu này?")) return;
    const r = await call(`/v1/registrations/mine/${b.dataset.withdraw}/withdraw`, { method: "POST" });
    toast(r.ok ? "Đã rút yêu cầu" : r.error); if (r.ok) show();
  }));
}

async function submit(ev) {
  ev.preventDefault();
  const f = ev.target, err = $("#err"), fd = new FormData(f);
  const roles = fd.getAll("role");
  const missing = [];
  if ((fd.get("display_name") || "").trim().length < 2) missing.push("họ và tên");
  if (!(fd.get("org_note") || "").trim()) missing.push("đơn vị công tác");
  if (!roles.length) missing.push("ít nhất một vai trò");
  if ((fd.get("reason") || "").trim().length < 10) missing.push("công việc cần làm (ít nhất 10 ký tự)");
  if (missing.length) { err.innerHTML = `<div class="alert bad">Còn thiếu: ${esc(missing.join(", "))}.</div>`; return; }
  const body = { display_name: fd.get("display_name").trim(), org_note: fd.get("org_note").trim(), requested_roles: roles,
                 reason: fd.get("reason").trim() };
  for (const k of ["email", "phone"]) if ((fd.get(k) || "").trim()) body[k] = fd.get(k).trim();
  $("#send").disabled = true;
  const r = await call("/v1/registrations", { method: "POST", body });
  $("#send").disabled = false;
  if (!r.ok) { err.innerHTML = `<div class="alert bad">${esc(r.error)}</div>`; return; }
  toast("Đã gửi yêu cầu, chờ kỹ sư công nghệ thông tin duyệt");
  show();
}

async function start() {
  const d = await (await fetch("/v1/disclaimers")).json();
  $("#disclaimers").innerHTML = `<ul>${d.items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  if (!(await init())) {
    main.innerHTML = `<div class="login card"><h1>Đăng ký tài khoản B1</h1>
      <p>Đăng nhập bằng tài khoản của bên cấp danh tính trước, rồi gửi yêu cầu cấp quyền vào B1.</p>
      <p><button class="primary" id="lg">Đăng nhập</button></p><p><a href="/">Chọn vai trò khác</a></p></div>`;
    $("#lg").addEventListener("click", login);
    return;
  }
  $("#who").innerHTML = `<button id="lo">Đăng xuất</button>`;
  $("#lo").addEventListener("click", logout);
  await show();
  main.focus();
}

start().catch((e) => { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; });
