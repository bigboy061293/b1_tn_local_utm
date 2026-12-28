// Kỹ sư công nghệ thông tin duyệt yêu cầu cấp tài khoản và rà soát tài khoản (F-12). Mọi thao tác cần MFA, có nhật ký.
import { accessToken, init, login, logout } from "./auth.js";
import { ORG_KIND, REG_STATUS, ROLES, roleName } from "./roles.js";

const $ = (s, el = document) => el.querySelector(s);
const main = $("#main"), dlg = $("#dlg");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const when = (t) => t ? new Date(t).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false }) : "—";
const day = (t) => t ? new Date(t).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" }) : "—";
const toast = (m) => { const d = document.createElement("div"); d.textContent = m; $("#toast").append(d); setTimeout(() => d.remove(), 6000); };
const badge = (s) => { const [t, c] = REG_STATUS[s] || [s, ""]; return `<span class="badge ${c}">${esc(t)}</span>`; };
const CUSTOMER = new Set(["customer_operator", "customer_training"]);

async function api(path, opts = {}) {
  const tok = await accessToken();
  if (!tok) { await login(); throw new Error("cần đăng nhập"); }
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
                                body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => null);
  if (!r.ok) { const d = data?.detail; throw new Error(Array.isArray(d) ? d.map((x) => `${x.loc?.slice(-1)[0]}: ${x.msg}`).join("; ") : d || `lỗi ${r.status}`); }
  return data;
}

let orgs = [], tab = "pending";
const orgName = (id) => orgs.find((o) => o.id === id)?.name || "";

async function render() {
  [orgs] = [(await api("/v1/organizations")).items];
  const counts = (await api("/v1/registrations?status=pending")).items.length;
  main.innerHTML = `<div class="tabs" role="tablist">
      <button role="tab" data-tab="pending" aria-selected="${tab === "pending"}">Chờ duyệt <span class="badge ${counts ? "warn" : ""}">${counts}</span></button>
      <button role="tab" data-tab="done" aria-selected="${tab === "done"}">Đã xử lý</button>
      <button role="tab" data-tab="users" aria-selected="${tab === "users"}">Tài khoản</button></div>
    <div id="pane" class="card"></div>`;
  main.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => { tab = b.dataset.tab; render().catch((e) => toast(e.message)); }));
  await ({ pending, done, users })[tab]();
}

async function pending() {
  const items = (await api("/v1/registrations?status=pending")).items;
  $("#pane").innerHTML = items.length ? `<table class="acts"><tr><th>Gửi lúc</th><th>Người đăng ký</th><th>Đơn vị (tự khai)</th><th>Vai trò xin</th><th>Lý do</th><th></th></tr>
    ${items.map((r) => `<tr><td>${when(r.created_at)}</td>
      <td><strong>${esc(r.display_name)}</strong><br><span class="muted mono">${esc(r.subject)}</span>
        ${r.email ? `<br>${esc(r.email)}` : ""}${r.phone ? `<br>${esc(r.phone)}` : ""}${r.mfa_at_request ? "" : `<br><span class="badge warn">đăng nhập không MFA</span>`}</td>
      <td>${esc(orgName(r.org_id) || r.org_note || "")}</td>
      <td>${r.requested_roles.map((x) => esc(roleName(x))).join("<br>")}</td>
      <td style="max-width:320px">${esc(r.reason)}</td>
      <td><div class="row"><button class="primary" data-approve="${r.id}">Duyệt…</button><button class="danger" data-reject="${r.id}">Từ chối…</button></div></td></tr>`).join("")}
    </table>` : `<p class="muted">Không có yêu cầu nào đang chờ.</p>`;
  $("#pane").querySelectorAll("[data-approve]").forEach((b) => b.addEventListener("click", () => approveDlg(items.find((x) => x.id === b.dataset.approve))));
  $("#pane").querySelectorAll("[data-reject]").forEach((b) => b.addEventListener("click", () => rejectDlg(items.find((x) => x.id === b.dataset.reject))));
}

async function done() {
  const all = (await api("/v1/registrations")).items.filter((r) => r.status !== "pending").reverse();
  $("#pane").innerHTML = all.length ? `<table><tr><th>Gửi lúc</th><th>Người đăng ký</th><th>Vai trò xin</th><th>Kết quả</th><th>Xử lý lúc</th><th>Ghi chú</th></tr>
    ${all.map((r) => `<tr><td>${when(r.created_at)}</td><td>${esc(r.display_name)}<br><span class="muted mono">${esc(r.subject)}</span></td>
      <td>${r.requested_roles.map((x) => esc(roleName(x))).join("<br>")}</td><td>${badge(r.status)}</td><td>${when(r.decided_at)}</td>
      <td>${esc(r.decision_note || "")}</td></tr>`).join("")}</table>` : `<p class="muted">Chưa có yêu cầu đã xử lý.</p>`;
}

async function users() {
  const items = (await api("/v1/users")).items;
  $("#pane").innerHTML = `<table><tr><th>Tên</th><th>Đơn vị</th><th>Vai trò đang hiệu lực</th><th>Hết hạn</th><th>Trạng thái</th></tr>
    ${items.map((u) => `<tr><td>${esc(u.display_name)}<br><span class="muted mono">${esc(u.subject)}</span></td><td>${esc(orgName(u.org_id))}</td>
      <td>${u.roles.map((r) => esc(roleName(r.role))).join("<br>") || "—"}</td><td>${day(u.expires_at)}</td>
      <td>${u.status === "active" ? `<span class="badge ok">Hoạt động</span>` : `<span class="badge bad">Đã khoá</span>`}</td></tr>`).join("")}</table>`;
}

function approveDlg(r) {
  const chosen = new Set(r.requested_roles);
  const in3m = new Date(Date.now() + 90 * 864e5).toISOString().slice(0, 10);
  dlg.innerHTML = `<form method="dialog" id="af">
    <h2 style="margin-top:0">Duyệt yêu cầu của ${esc(r.display_name)}</h2>
    <p class="muted">Đơn vị tự khai: ${esc(r.org_note || orgName(r.org_id) || "—")}. Lý do: ${esc(r.reason)}</p>
    <h3>Vai trò cấp</h3><p class="muted" style="margin-top:0">Đã chọn sẵn vai trò xin; bỏ bớt nếu không cần.</p>
    <div class="grid2">${Object.entries(ROLES).map(([k, [name]]) => `<label class="chk"><input type="checkbox" name="role" value="${k}" ${chosen.has(k) ? "checked" : ""}> ${esc(name)}</label>`).join("")}</div>
    <div class="grid2" style="margin-top:10px">
      <div><label for="ao">Đơn vị</label><select id="ao" name="org_id"><option value="">— không gắn đơn vị —</option>
        ${orgs.map((o) => `<option value="${o.id}" ${o.id === r.org_id ? "selected" : ""}>${esc(o.name)} (${esc(ORG_KIND[o.kind] || o.kind)})</option>`).join("")}
        <option value="__new">+ Thêm đơn vị mới…</option></select></div>
      <div><label for="ax">Hết hạn tài khoản <span id="xreq"></span></label><input id="ax" name="expires" type="date" min="${new Date().toISOString().slice(0, 10)}"></div>
    </div>
    <div id="neworg" hidden class="grid2" style="margin-top:10px">
      <div><label for="non">Tên đơn vị mới</label><input id="non" value="${esc(r.org_note || "")}" maxlength="200"></div>
      <div><label for="nok">Loại</label><select id="nok">${Object.entries(ORG_KIND).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select></div>
    </div>
    <label for="an" style="margin-top:10px">Ghi chú (người đăng ký đọc được)</label><textarea id="an" name="note" rows="2" maxlength="2000" style="width:100%"></textarea>
    <div id="aerr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button value="cancel" type="button" id="ac">Huỷ</button><button class="primary" id="ok" type="submit">Duyệt và tạo tài khoản</button></div>
  </form>`;
  const f = $("#af"), sel = $("#ao"), exp = $("#ax");
  const sync = () => {
    const cust = [...f.querySelectorAll("[name=role]:checked")].some((x) => CUSTOMER.has(x.value));
    $("#xreq").textContent = cust ? "(bắt buộc với khách hàng)" : "(không bắt buộc)";
    if (cust && !exp.value) exp.value = in3m;
    $("#neworg").hidden = sel.value !== "__new";
    if (sel.value === "__new" && cust) $("#nok").value = "customer";
  };
  f.addEventListener("change", sync); sync();
  $("#ac").addEventListener("click", () => dlg.close());
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const roles = [...f.querySelectorAll("[name=role]:checked")].map((x) => x.value);
    if (!roles.length) { $("#aerr").innerHTML = `<div class="alert bad">Chọn ít nhất một vai trò.</div>`; return; }
    $("#ok").disabled = true;
    try {
      let org_id = sel.value || null;
      if (org_id === "__new") {
        const o = await api("/v1/organizations", { method: "POST", body: { name: $("#non").value.trim(), kind: $("#nok").value } });
        orgs.push(o); org_id = o.id;
      }
      const body = { roles, org_id };
      if (exp.value) body.expires_at = `${exp.value}T23:59:59+07:00`;
      if ($("#an").value.trim()) body.note = $("#an").value.trim();
      await api(`/v1/registrations/${r.id}/approve`, { method: "POST", body });
      dlg.close(); toast(`Đã tạo tài khoản cho ${r.display_name}`); render();
    } catch (e) { $("#aerr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; $("#ok").disabled = false; }
  });
  dlg.showModal();
}

function rejectDlg(r) {
  dlg.innerHTML = `<form method="dialog" id="rf"><h2 style="margin-top:0">Từ chối yêu cầu của ${esc(r.display_name)}</h2>
    <label for="rn">Lý do (người đăng ký đọc được) *</label><textarea id="rn" rows="3" minlength="5" maxlength="2000" style="width:100%" required></textarea>
    <div id="rerr"></div>
    <div class="inline" style="justify-content:flex-end;margin-top:12px"><button type="button" id="rc">Huỷ</button><button class="danger" id="rok" type="submit">Từ chối</button></div></form>`;
  $("#rc").addEventListener("click", () => dlg.close());
  $("#rf").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const note = $("#rn").value.trim();
    if (note.length < 5) { $("#rerr").innerHTML = `<div class="alert bad">Ghi lý do (ít nhất 5 ký tự).</div>`; return; }
    try { await api(`/v1/registrations/${r.id}/reject`, { method: "POST", body: { note } }); dlg.close(); toast("Đã từ chối"); render(); }
    catch (e) { $("#rerr").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; }
  });
  dlg.showModal();
}

async function start() {
  const d = await (await fetch("/v1/disclaimers")).json();
  $("#disclaimers").innerHTML = `<ul>${d.items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  if (!(await init())) {
    main.innerHTML = `<div class="login card"><h1>Tài khoản B1</h1><button class="primary" id="lg">Đăng nhập</button><p><a href="/">Chọn vai trò khác</a></p></div>`;
    $("#lg").addEventListener("click", login);
    return;
  }
  const me = await api("/v1/me");
  $("#who").innerHTML = `<span>${esc(me.display_name)}</span><button id="lo">Đăng xuất</button>`;
  $("#lo").addEventListener("click", logout);
  if (!me.roles.includes("it_engineer")) { main.innerHTML = `<div class="alert bad">Chỉ kỹ sư công nghệ thông tin quản lý tài khoản.</div>`; return; }
  if (!me.mfa) { main.innerHTML = `<div class="alert bad">Quản lý tài khoản cần đăng nhập có xác thực đa yếu tố. Đăng xuất rồi đăng nhập lại với mã xác thực.</div>`; return; }
  await render();
}

start().catch((e) => { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; });
