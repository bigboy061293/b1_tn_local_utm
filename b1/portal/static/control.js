// Thang dừng 3 cấp (F-07), lệnh tới phương tiện, nhiệm vụ an ninh – quốc phòng (F-08), báo cáo sự cố (F-09) trên /ops/live.
// Mọi thao tác ra lệnh đi qua một bảng xác nhận ngay trong trang (không dùng hộp thoại của trình duyệt), ghi rõ phạm vi và lý do.
const ACTION = { LAND: "Hạ cánh tại chỗ", RTL: "Quay về điểm cất cánh", HOLD: "Dừng tại chỗ (lơ lửng)" };
const LEVEL = { 1: "Cấp 1 – dừng thiết bị", 2: "Cấp 2 – dừng khối", 3: "Cấp 3 – dừng toàn hành lang" };
const CSTATE = { issued: ["Đã lập", ""], sent: ["Đã gửi", ""], acknowledged: ["Đã xác nhận", "warn"], executing: ["Đang thi hành", "warn"],
  completed: ["Đã xong", "ok"], rejected: ["Bị từ chối", "bad"], failed: ["Thất bại", "bad"], superseded: ["Đã thay", ""], cancelled: ["Đã huỷ", ""] };
const OPEN = ["issued", "sent", "acknowledged", "executing"];

export function mountControl({ api, esc, toast, me, hhmmss, flights, blocks }) {
  const canStop = (me.roles.includes("corridor_head") || me.roles.includes("duty_safety_officer")) && me.mfa;
  const canMission = me.roles.includes("corridor_head") && me.mfa;
  const el = document.getElementById("control");
  let stops = [], commands = [], missions = [], incidents = [], pending = null, form = null;
  let blockSel = null;  // khối đang chọn ở "Dừng khối": giữ qua các lần vẽ lại 2 giây một lần, kẻo lệnh dừng rơi vào khối khác
  const ref = (fid) => { const f = flights().find((x) => x.flight_id === fid); return f ? (f.request_ref || f.uas_id) : null; };
  const sec = (v) => v == null ? "—" : `${v.toFixed(1)} s`;
  const blockName = (id) => (blocks().find((b) => b.id === id) || {}).name || id;

  function scopeText(s) {
    if (s.level === 1) return `chuyến ${esc(ref(s.flight_id) || s.flight_id?.slice(0, 8))}`;
    if (s.level === 2) return esc(blockName(s.block_id));
    return "toàn hành lang";
  }

  function confirmPanel() {
    if (!pending) return "";
    const p = pending;
    const what = p.level === 1 ? `chuyến ${esc(p.label)}` : p.level === 2 ? esc(blockName(p.block_id)) : "TOÀN HÀNH LANG";
    return `<div class="confirm" role="group" aria-label="Xác nhận lệnh dừng">
      <strong>${esc(LEVEL[p.level])}: ${what}</strong>
      <label>Phương tiện đang bay phải <select id="c-action">${Object.entries(ACTION).map(([k, v]) =>
        `<option value="${k}" ${k === p.action ? "selected" : ""}>${v}</option>`).join("")}</select></label>
      <label>Lý do <input id="c-reason" maxlength="500" placeholder="Ít nhất 3 ký tự, ghi vào lệnh và nhật ký" value="${esc(p.reason || "")}"></label>
      <p class="muted">${p.level === 1 ? "Chuyến đã cho phép mà chưa bay sẽ bị rút cho phép." :
        "Chuyến đã cho phép mà chưa bay trong phạm vi bị rút cho phép; không cho phép cất cánh mới tới khi gỡ dừng."}</p>
      <div class="row"><button class="danger" id="c-go">Ra lệnh dừng</button><button id="c-cancel">Huỷ</button></div></div>`;
  }

  function liftForm(kind, id) {
    return `<div class="confirm" role="group"><strong>${kind === "lift" ? "Gỡ lệnh dừng" : "Kết thúc nhiệm vụ"}: cần văn bản xác nhận của Ban công tác liên ngành</strong>
      <label>Số văn bản <input id="l-ref" maxlength="200"></label><label>Người, đơn vị xác nhận <input id="l-by" maxlength="200"></label>
      <div class="row"><button class="primary" data-do="${kind}" data-id="${id}">${kind === "lift" ? "Gỡ dừng" : "Kết thúc nhiệm vụ"}</button>
      <button data-close="1">Huỷ</button></div></div>`;
  }

  function missionForm() {
    const end = new Date(Date.now() + 3 * 3600e3);
    const local = new Date(end.getTime() - end.getTimezoneOffset() * 60e3).toISOString().slice(0, 16);
    return `<div class="confirm" role="group"><strong>Kích hoạt chế độ phục vụ nhiệm vụ an ninh – quốc phòng</strong>
      <label>Số văn bản yêu cầu <input id="m-ref" maxlength="200"></label><label>Cơ quan yêu cầu <input id="m-ag" maxlength="200"></label>
      <fieldset><legend>Khối (để trống: toàn hành lang)</legend>${blocks().map((b) => `<label class="inline"><input type="checkbox" name="m-b" value="${b.id}"> ${esc(b.name)}</label>`).join(" ")}</fieldset>
      <label>Kết thúc lúc <input id="m-end" type="datetime-local" value="${local}"></label>
      <p class="muted">Huỷ mọi lịch trong vùng và khung giờ, lệnh hạ cánh cho mọi phương tiện đang bay trong vùng, chặn xếp lịch mới.</p>
      <div class="row"><button class="danger" data-do="mission">Kích hoạt nhiệm vụ</button><button data-close="1">Huỷ</button></div></div>`;
  }

  function signForm(x) {
    return `<div class="confirm" role="group"><strong>Ký báo cáo ${esc(x.ref)}</strong>
      <label>Tường thuật <textarea id="s-text" rows="4" maxlength="4000" placeholder="Diễn biến, xử lý, hậu quả"></textarea></label>
      <label class="inline"><input type="checkbox" id="s-ok"> Tôi xác nhận nội dung báo cáo và bản nháp tự động là đúng</label>
      <p class="muted">Phải đăng nhập lại trong 10 phút gần nhất. Ký xong không sửa được.</p>
      <div class="row"><button class="primary" data-do="sign" data-id="${x.id}">Ký và nộp</button><button data-close="1">Huỷ</button></div></div>`;
  }

  function due(x) {
    if (x.state !== "draft") return `<span class="badge ok">Đã nộp ${hhmmss(x.signed_at)}</span>`;
    const left = (Date.parse(x.due_at) - Date.now()) / 1000;
    const c = left < 0 ? "bad" : left < 120 ? "warn" : "";
    const t = left < 0 ? `quá hạn ${Math.ceil(-left / 60)} phút` : `còn ${Math.floor(left / 60)}:${String(Math.floor(left % 60)).padStart(2, "0")}`;
    return `<span class="badge ${c}">Nháp, ${t}</span>`;
  }

  function draw() {
    const active = stops.filter((s) => s.state === "active");
    const recent = commands.slice(0, 12);
    el.innerHTML = `
      <div class="card"><h2 style="margin-top:0">Thang dừng</h2>
        ${canStop ? `<div class="stopbar"><label>Khối <select id="s-block">${blocks().map((b) => `<option value="${b.id}" ${b.id === blockSel ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select></label>
          <button class="danger" id="s-blk">Dừng khối</button><button class="danger" id="s-all">Dừng toàn hành lang</button></div>
          <p class="muted" style="font-size:12px">Dừng một chuyến: nút “Dừng” trong bảng chuyến đang bay.</p>` :
          `<p class="muted">Chỉ Cán bộ an toàn bay trực ban và Trưởng bộ phận (đang trực, có xác thực đa yếu tố) ra lệnh dừng.</p>`}
        ${confirmPanel()}
        <h3>Lệnh dừng đang hiệu lực</h3>
        ${active.length ? active.map((s) => `<div class="alertrow bad"><div><strong>${esc(s.ref)}</strong> ${esc(LEVEL[s.level])}, ${scopeText(s)}:
            ${esc(ACTION[s.action])} <small>${hhmmss(s.issued_at)}</small></div><div>${esc(s.reason)}</div>
            <div><small>${s.command_ids.length} lệnh tới phương tiện, ${s.suspended_flight_ids.length} chuyến bị rút cho phép. Người ra lệnh: ${esc(s.issued_by_label)}</small></div>
            ${s.mission_id ? `<div><small>Thuộc nhiệm vụ: chỉ gỡ khi kết thúc nhiệm vụ.</small></div>` :
              canStop ? (form?.kind === "lift" && form.id === s.id ? liftForm("lift", s.id) : `<div class="row"><button data-form="lift" data-id="${s.id}">Gỡ dừng…</button></div>`) : ""}
          </div>`).join("") : `<p class="muted">Không có.</p>`}
      </div>
      <div class="card"><h2 style="margin-top:0">Lệnh tới phương tiện</h2>
        ${recent.length ? `<table class="cmds"><tr><th>Giờ</th><th>Chuyến</th><th>Lệnh</th><th>Trạng thái</th><th>Kênh</th><th>Xác nhận</th><th>Thi hành</th></tr>
          ${recent.map((c) => { const [t, k] = CSTATE[c.state] || [c.state, ""];
            return `<tr class="${OPEN.includes(c.state) ? "open" : ""}"><td>${hhmmss(c.issued_at)}</td><td>${esc(ref(c.flight_id) || c.uas_id)}</td>
              <td title="${esc(c.reason)}">${esc(c.kind)}<br><small>${esc(c.source === "geofence" ? "rào địa lý" : c.source === "mission" ? "nhiệm vụ" : "lệnh dừng")}</small></td>
              <td><span class="badge ${k}">${t}</span>${c.closed_reason && ["rejected", "failed"].includes(c.state) ? `<br><small>${esc(c.ack_detail || c.closed_reason)}</small>` : ""}</td>
              <td>${esc(c.ack_channel || (c.sends[0] || {}).channel || "—")}</td><td>${sec(c.latency_s.ack)}</td><td>${sec(c.latency_s.executing)}</td></tr>`; }).join("")}</table>
          <p class="muted" style="font-size:12px">Quá 5 giây chưa xác nhận hoặc 30 giây chưa thấy thi hành: có cảnh báo, gọi điện cho người điều khiển.</p>`
          : `<p class="muted">Chưa có lệnh.</p>`}
      </div>
      <div class="card"><h2 style="margin-top:0">Nhiệm vụ an ninh – quốc phòng</h2>
        ${missions.length ? missions.map((m) => `<div class="alertrow bad"><div><strong>${esc(m.ref)}</strong> ${esc(m.request_reference)}, ${esc(m.requesting_agency)}</div>
            <div>${m.block_ids.map(blockName).map(esc).join(", ")} đến ${hhmmss(m.ends_at)} ${new Date(m.ends_at).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" })};
            đã huỷ ${m.cancelled_flights.length} lịch.</div>
            ${canMission ? (form?.kind === "end" && form.id === m.id ? liftForm("end", m.id) : `<div class="row"><button data-form="end" data-id="${m.id}">Kết thúc nhiệm vụ…</button></div>`) : ""}
          </div>`).join("") : `<p class="muted">Không có nhiệm vụ đang hiệu lực.</p>`}
        ${canMission ? (form?.kind === "mission" ? missionForm() : `<button data-form="mission">Kích hoạt nhiệm vụ…</button>`) : ""}
      </div>
      <div class="card"><h2 style="margin-top:0">Báo cáo sự cố</h2>
        ${incidents.length ? incidents.slice(0, 10).map((x) => `<div class="alertrow ${x.state === "draft" ? "warn" : ""}"><div><strong>${esc(x.ref)}</strong> ${due(x)} <small>${hhmmss(x.started_at)}</small></div>
            <div>${esc(x.title)}</div>
            ${x.state === "draft" && canStop ? (form?.kind === "sign" && form.id === x.id ? signForm(x) : `<div class="row"><button data-form="sign" data-id="${x.id}">Ký…</button></div>`) : ""}
          </div>`).join("") : `<p class="muted">Chưa có báo cáo.</p>`}
      </div>`;
  }

  async function refresh() {
    try {
      [stops, commands, missions, incidents] = await Promise.all([api("/v1/stops?active=true").then((r) => r.items), api("/v1/commands").then((r) => r.items),
        api("/v1/missions?active=true").then((r) => r.items), api("/v1/incidents").then((r) => r.items)]);
    } catch (e) { return; }
    if (!pending && !form) draw();  // đang mở bảng xác nhận hoặc biểu mẫu thì không vẽ lại, để không mất chữ đang nhập
  }

  async function act(fn, ok, btn) {
    btn.disabled = true;  // không vẽ lại trước khi có kết quả: lỗi thì giữ nguyên chữ đã nhập
    try { await fn(); } catch (e) { toast(e.message); btn.disabled = false; return; }
    toast(ok); pending = null; form = null;
    await refresh(); draw();
  }

  el.addEventListener("change", (ev) => { if (ev.target.id === "s-block") blockSel = ev.target.value; });
  el.addEventListener("click", async (ev) => {
    const t = ev.target.closest("button");
    if (!t) return;
    if (t.id === "s-blk") { pending = { level: 2, block_id: blockSel || document.getElementById("s-block").value, action: "LAND" }; form = null; draw(); }
    else if (t.id === "s-all") { pending = { level: 3, action: "LAND" }; form = null; draw(); }
    else if (t.id === "c-cancel") { pending = null; draw(); }
    else if (t.id === "c-go") {
      const reason = document.getElementById("c-reason").value.trim(), action = document.getElementById("c-action").value;
      if (reason.length < 3) { toast("Ghi lý do (ít nhất 3 ký tự)"); return; }
      const p = pending;
      await act(() => api("/v1/stops", { method: "POST", body: { level: p.level, action, reason, flight_id: p.flight_id, block_id: p.block_id } }),
                `Đã ra lệnh dừng (${LEVEL[p.level]})`, t);
    } else if (t.dataset.form) { form = { kind: t.dataset.form, id: t.dataset.id }; pending = null; draw(); }
    else if (t.dataset.close) { form = null; draw(); }
    else if (t.dataset.do === "lift" || t.dataset.do === "end") {
      const body = { reference: document.getElementById("l-ref").value.trim(), confirmed_by: document.getElementById("l-by").value.trim() };
      if (body.reference.length < 2 || body.confirmed_by.length < 2) { toast("Ghi số văn bản và người xác nhận"); return; }
      const url = t.dataset.do === "lift" ? `/v1/stops/${t.dataset.id}/lift` : `/v1/missions/${t.dataset.id}/end`;
      await act(() => api(url, { method: "POST", body }), t.dataset.do === "lift" ? "Đã gỡ lệnh dừng" : "Đã kết thúc nhiệm vụ", t);
    } else if (t.dataset.do === "mission") {
      const endv = document.getElementById("m-end").value;
      const body = { request_reference: document.getElementById("m-ref").value.trim(), requesting_agency: document.getElementById("m-ag").value.trim(),
                     block_ids: [...el.querySelectorAll("input[name=m-b]:checked")].map((x) => x.value), ends_at: endv ? new Date(endv).toISOString() : null };
      if (body.request_reference.length < 2 || body.requesting_agency.length < 2 || !body.ends_at) { toast("Ghi số văn bản, cơ quan yêu cầu và giờ kết thúc"); return; }
      if (!body.block_ids.length) body.block_ids = null;
      await act(() => api("/v1/missions", { method: "POST", body }), "Đã kích hoạt nhiệm vụ", t);
    } else if (t.dataset.do === "sign") {
      const narrative = document.getElementById("s-text").value.trim();
      if (!document.getElementById("s-ok").checked || narrative.length < 10) { toast("Ghi tường thuật (ít nhất 10 ký tự) và đánh dấu xác nhận"); return; }
      await act(() => api(`/v1/incidents/${t.dataset.id}/sign`, { method: "POST", body: { narrative, confirm: true } }), "Đã ký báo cáo sự cố", t);
    }
  });

  draw();
  refresh();
  setInterval(refresh, 2000);
  return {
    canStop,
    refresh,
    stopFlight(fid, label) {
      pending = { level: 1, flight_id: fid, label, action: "LAND" }; form = null; draw();
      el.scrollIntoView({ behavior: "smooth", block: "start" });
      document.getElementById("c-reason")?.focus();
    },
  };
}
