// Vận hành – Bay khu vực ngoài hành lang trên bản đồ vệ tinh: khối hành lang, vùng khu vực đã xếp lịch 7 ngày tới, chuyến đang bay với
// toạ độ hiện tại (cập nhật mỗi giây từ /v1/live), ô toạ độ con trỏ và vị trí của máy đang dùng.
import { accessToken, init, login, logout } from "./auth.js";
import { L, fmtLatLng, ringLatLngs, satMap } from "./satmap.js";

const main = document.getElementById("main");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hhmm = (t) => t ? new Date(t).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" }) : "—";

const hm = (t) => new Date(t).toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", hour12: false });
const day = (t) => new Date(t).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit" });
const span = (a, b) => `${day(a)} ${hm(a)}–${hm(b)}`;

async function api(path) {
  const tok = await accessToken();
  if (!tok) { await login(); throw new Error("cần đăng nhập"); }
  const r = await fetch(path, { headers: { Authorization: `Bearer ${tok}` } });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(data?.detail || `lỗi ${r.status}`);
  return data;
}

async function start() {
  const d = await (await fetch("/v1/disclaimers")).json();
  document.getElementById("disclaimers").innerHTML = `<ul>${d.items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  if (!(await init())) {
    main.innerHTML = `<div class="login card"><h1>Bay khu vực</h1><p>Dành cho cán bộ bộ phận quản lý hành lang.</p><button class="primary" id="lg">Đăng nhập</button><p><a href="/">Chọn vai trò khác</a></p></div>`;
    document.getElementById("lg").addEventListener("click", login);
    return;
  }
  const me = await api("/v1/me");
  document.getElementById("who").innerHTML = `<span>${esc(me.display_name)}</span><button id="lo">Đăng xuất</button>`;
  document.getElementById("lo").addEventListener("click", logout);
  main.innerHTML = `<div class="opsgrid live"><section class="card mapcard"><div id="map" class="satmap" style="height:620px"></div>
      <div class="legend"><span><i style="background:#4fc3f7"></i>Khối hành lang</span><span><i style="background:#ff9800"></i>Vùng bay khu vực</span>
      <span><i style="background:#2ecc71"></i>Chuyến tuân thủ</span><span><i style="background:#e53935"></i>Không tuân thủ</span></div></section>
    <section><div class="card"><h2 style="margin-top:0">Chuyến đang bay</h2><div id="flt"><p class="muted">Đang tải…</p></div></div>
      <div class="card"><h2 style="margin-top:0">Vùng bay khu vực 7 ngày tới</h2><div id="areas"></div></div></section></div>`;
  const { map } = await satMap(document.getElementById("map"), { center: [11.35, 106.3], zoom: 10 });
  const now = new Date(), until = new Date(now.getTime() + 7 * 86400e3);
  const [st, occ] = await Promise.all([api("/v1/airspace/state"),
    api(`/v1/area/occupancy?start=${encodeURIComponent(now.toISOString())}&end=${encodeURIComponent(until.toISOString())}`)]);
  const all = [];
  for (const b of st.blocks.filter((x) => x.kind !== "area")) {
    all.push(L.polygon(ringLatLngs(b.geometry), { color: "#4fc3f7", weight: 1.5, fillOpacity: b.status === "active" ? 0.18 : 0.05,
      dashArray: b.status === "active" ? null : "5 4" }).bindTooltip(`${esc(b.name)} (${esc(b.id)})`).addTo(map));
  }
  const active = new Set(st.blocks.filter((b) => b.kind === "area" && b.status === "active").map((b) => b.id));
  const areaLayers = new Map();
  for (const a of occ.items) {
    if (areaLayers.has(a.block_id)) continue;
    const on = active.has(a.block_id);
    const pg = L.polygon(ringLatLngs(a.geometry), { color: "#ff9800", weight: 2, fillOpacity: on ? 0.25 : 0.08, dashArray: on ? null : "6 4" })
      .bindTooltip(`${esc(a.name)} (${esc(a.block_id)})<br>${a.floor_m}–${a.ceiling_m} m ${esc(a.ref)}`).addTo(map);
    areaLayers.set(a.block_id, pg); all.push(pg);
  }
  if (all.length) map.fitBounds(L.featureGroup(all).getBounds().pad(0.05));
  document.getElementById("areas").innerHTML = occ.items.length ? `<table><tr><th>Vùng</th><th>Số</th><th>Giờ</th><th>Tầng</th><th>Vùng trời</th></tr>
    ${occ.items.map((a) => `<tr><td><a href="#" data-zoom="${esc(a.block_id)}">${esc(a.name)}</a><br><span class="mono muted">${esc(a.block_id)}</span></td>
      <td class="mono">${esc(a.queue_no)}</td><td>${span(a.starts_at, a.ends_at)}</td><td>${a.floor_m}–${a.ceiling_m} m</td>
      <td>${active.has(a.block_id) ? "Đang kích hoạt" : "Chưa kích hoạt"}</td></tr>`).join("")}</table>`
    : `<p class="muted">Không có vùng bay khu vực đã xếp lịch trong 7 ngày tới.</p>`;
  document.getElementById("areas").addEventListener("click", (ev) => {
    const id = ev.target.dataset.zoom; if (!id) return; ev.preventDefault();
    map.fitBounds(areaLayers.get(id).getBounds().pad(0.3));
  });

  const markers = new Map();
  const tick = async () => {
    let snap;
    try { snap = await api("/v1/live"); } catch (e) { document.getElementById("flt").innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; return; }
    const seen = new Set();
    for (const f of snap.flights) {
      seen.add(f.flight_id);
      const ok = f.conformance !== "nonconforming";
      const ll = [f.lat, f.lon];
      let m = markers.get(f.flight_id);
      if (!m) { m = L.circleMarker(ll, { radius: 7, weight: 2, color: "#fff" }).addTo(map); markers.set(f.flight_id, m); }
      m.setLatLng(ll).setStyle({ fillColor: ok ? "#2ecc71" : "#e53935", fillOpacity: 1 })
        .bindTooltip(`${esc(f.request_ref || f.uas_id)}<br>${fmtLatLng(f.lat, f.lon)}<br>${f.alt_agl ?? "—"} m AGL`, { permanent: false });
    }
    for (const [id, m] of markers) if (!seen.has(id)) { m.remove(); markers.delete(id); }
    document.getElementById("flt").innerHTML = snap.flights.length ? `<table><tr><th>Chuyến</th><th>Toạ độ hiện tại</th><th>Độ cao</th><th>Tuân thủ</th></tr>
      ${snap.flights.map((f) => `<tr><td class="mono">${esc(f.request_ref || "")}<br><span class="muted">${esc(f.uas_id)}</span></td>
        <td class="mono" style="font-size:12px">${fmtLatLng(f.lat, f.lon)}</td><td>${f.alt_agl ?? "—"} m</td>
        <td>${f.conformance === "nonconforming" ? '<span class="badge bad">Không</span>' : '<span class="badge ok">Có</span>'}</td></tr>`).join("")}</table>`
      : `<p class="muted">Không có chuyến đang bay.</p>`;
  };
  await tick();
  setInterval(tick, 1000);
}

start().catch((e) => { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; });
