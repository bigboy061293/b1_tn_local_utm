// Báo cáo kết quả bay thử (F-10): danh sách nháp và đã ký, xem 11 nhóm, viết mục tiêu, kết luận, ghi chú, ký, tải PDF.
import { accessToken, init, login, logout } from "./auth.js";

const main = document.getElementById("main");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const tz = { timeZone: "Asia/Ho_Chi_Minh", hour12: false };
const when = (t) => t ? new Date(t).toLocaleString("vi-VN", tz) : "—";
function toast(msg) { const d = document.createElement("div"); d.textContent = msg; document.getElementById("toast").append(d); setTimeout(() => d.remove(), 5000); }

async function api(path, opts = {}) {
  const tok = await accessToken();
  if (!tok) { await login(); throw new Error("cần đăng nhập"); }
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
                                body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(data?.detail || `lỗi ${r.status}`);
  return data;
}

let me, canEdit = false, canSign = false, cur = null;

function val(v, labels, depth = 0) {
  if (v == null || (typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length)) return "—";
  if (v === true) return "có"; if (v === false) return "không";
  if (Array.isArray(v)) return v.length ? (typeof v[0] === "object" ? `<ul>${v.map((x) => `<li>${esc(Object.entries(x).filter(([, b]) => b != null && typeof b !== "object").map(([a, b]) => `${labels[a] || a}: ${b}`).join(", "))}</li>`).join("")}</ul>` : esc(v.join(", "))) : "không có";
  if (typeof v === "object") return table(v, labels, depth + 1);
  return esc(v);
}
function table(obj, labels, depth = 0) {
  const keys = Object.keys(labels), order = (k) => { const i = keys.indexOf(k); return i < 0 ? 999 : i; };
  return `<table class="cmds">${Object.entries(obj).sort((a, b) => order(a[0]) - order(b[0])).map(([k, v]) =>
    `<tr><th style="width:42%">${esc(labels[k] || k)}</th><td>${val(v, labels, depth)}</td></tr>`).join("")}</table>`;
}

async function openReport(id) {
  cur = await api(`/v1/reports/${id}`);
  const r = cur, L = r.labels, draft = r.state === "draft", edit = draft && canEdit;
  const note = (k) => edit ? `<label class="muted" style="display:block;margin-top:6px">Ghi chú<textarea data-note="${k}" rows="2" style="width:100%">${esc(r.text.notes?.[k] || "")}</textarea></label>`
    : (r.text.notes?.[k] ? `<p><i>Ghi chú:</i> ${esc(r.text.notes[k])}</p>` : "");
  document.getElementById("rep").innerHTML = `<div class="card">
    <h2 style="margin-top:0">Báo cáo ${esc(r.request_ref || r.flight_id.slice(0, 8))} – phiên bản ${r.version} ${draft ? (r.overdue ? '<span class="badge bad">Quá hạn ký</span>' : '<span class="badge warn">Nháp</span>') : '<span class="badge ok">Đã ký</span>'}</h2>
    <p class="muted" style="font-size:13px">Hạ cánh ${when(r.landed_at)}; B1 lập nháp ${when(r.draft_at)} (${r.draft_after_landing_s != null ? Math.round(r.draft_after_landing_s) + " giây sau hạ cánh" : ""});
      hạn ký ${when(r.due_at)}. Dựa trên gói hồ sơ SHA-256 <code>${esc(r.record_sha256.slice(0, 16))}…</code>
      · <a href="/ops/replay?record=${r.record_id}">Phát lại đúng gói này</a>
      ${r.state === "signed" ? ` · <a href="#" id="pdf">Tải PDF đã ký</a> (SHA-256 <code>${esc(r.pdf_sha256.slice(0, 16))}…</code>), ký bởi ${esc(r.signed_by_label)} lúc ${when(r.signed_at)}` : ""}</p>
    ${r.groups.map((g, i) => `<section class="rgroup"><h3>${i + 1}. ${esc(g.title)}</h3>
      ${g.key === "objectives" ? (edit ? `<textarea id="t-obj" rows="3" style="width:100%" placeholder="Mục tiêu, phạm vi, phương án bay thử">${esc(r.text.objectives)}</textarea>` : `<p>${esc(r.text.objectives || "—")}</p>`)
      : g.key === "limitations" ? `<ul>${r.content.limitations.statements.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          <p class="muted" style="font-size:13px">Chưa có trong hồ sơ: ${esc(r.content.limitations.not_included.join("; "))}</p>
          <h4>Kết luận</h4>${edit ? `<textarea id="t-con" rows="3" style="width:100%">${esc(r.text.conclusion)}</textarea>` : `<p>${esc(r.text.conclusion || "—")}</p>`}`
      : table(r.content[g.key] || {}, L)}${note(g.key)}</section>`).join("")}
    ${edit ? `<div class="row" style="margin-top:12px"><button class="primary" id="save">Lưu nháp</button></div>` : ""}
    ${draft && canSign ? `<div class="confirm" style="margin-top:14px"><p><b>Ký báo cáo.</b> Sau khi ký, báo cáo không sửa được; B1 lưu PDF và chữ ký kèm mã băm.</p>
      <label class="inline"><input type="checkbox" id="s-ok"> Tôi đã đọc toàn bộ báo cáo và phần giới hạn phép đo</label>
      <div class="row"><button class="danger" id="sign">Ký báo cáo</button></div></div>` : ""}</div>`;
  document.getElementById("save")?.addEventListener("click", () => save().catch((e) => toast(e.message)));
  document.getElementById("sign")?.addEventListener("click", async () => {
    if (!document.getElementById("s-ok").checked) { toast("Đánh dấu đã đọc trước khi ký."); return; }
    try { if (canEdit) await save(true); await api(`/v1/reports/${r.id}/sign`, { method: "POST", body: { confirm: true } });
          toast("Đã ký báo cáo."); await list(); await openReport(r.id); } catch (e) { toast(e.message); }
  });
  document.getElementById("pdf")?.addEventListener("click", async (ev) => {
    ev.preventDefault();
    const tok = await accessToken();
    const b = await (await fetch(`/v1/reports/${r.id}/pdf`, { headers: { Authorization: `Bearer ${tok}` } })).blob();
    const a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = `BCKQ-${r.request_ref || r.id}.pdf`; a.click();
  });
}

async function save(quiet = false) {
  const notes = {};
  document.querySelectorAll("[data-note]").forEach((t) => { notes[t.dataset.note] = t.value.trim(); });
  cur = { ...cur, ...(await api(`/v1/reports/${cur.id}`, { method: "PATCH", body: {
    objectives: document.getElementById("t-obj").value.trim(), conclusion: document.getElementById("t-con").value.trim(), notes } })) };
  if (!quiet) toast("Đã lưu nháp.");
}

async function list() {
  const d = await api("/v1/reports?limit=200");
  document.getElementById("list").innerHTML = d.items.length ? `<table class="recs"><tr><th>Chuyến</th><th>UAS ID</th><th>Phiên bản</th><th>Trạng thái</th><th>Hạn ký</th><th></th></tr>
    ${d.items.map((r) => `<tr><td>${esc(r.request_ref || r.flight_id.slice(0, 8))}</td><td>${esc(r.uas_id || "")}</td><td>${r.version}</td>
      <td>${r.state === "signed" ? "Đã ký" : r.overdue ? "<b style='color:#c0392b'>Quá hạn</b>" : "Nháp"}</td><td>${when(r.due_at)}</td>
      <td><button class="sm" data-open="${r.id}">Xem</button></td></tr>`).join("")}</table>` : `<p class="muted">Chưa có báo cáo. B1 lập nháp ngay khi có gói hồ sơ sau hạ cánh.</p>`;
}

async function start() {
  const d = await (await fetch("/v1/disclaimers")).json();
  document.getElementById("disclaimers").innerHTML = `<ul>${d.items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  if (!(await init())) {
    main.innerHTML = `<div class="login card"><h1>Báo cáo kết quả bay thử</h1><button class="primary" id="lg">Đăng nhập</button><p><a href="/">Chọn vai trò khác</a></p></div>`;
    document.getElementById("lg").addEventListener("click", login);
    return;
  }
  me = await api("/v1/me");
  canEdit = me.roles.some((r) => r === "corridor_head" || r === "flight_test_technician");
  canSign = me.roles.includes("corridor_head") && me.mfa;
  document.getElementById("who").innerHTML = `<span>${esc(me.display_name)}</span><button id="lo">Đăng xuất</button>`;
  document.getElementById("lo").addEventListener("click", logout);
  main.innerHTML = `<div class="card"><h2 style="margin-top:0">Báo cáo kết quả bay thử</h2><div id="list"></div></div><div id="rep"></div>`;
  main.addEventListener("click", (ev) => { const id = ev.target.dataset.open; if (id) { history.replaceState(null, "", `?report=${id}`); openReport(id).catch((e) => toast(e.message)); } });
  await list();
  const q = new URLSearchParams(location.search).get("report");
  if (q) await openReport(q);
}

start().catch((e) => { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; });
