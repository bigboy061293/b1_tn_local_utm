// Phát lại một chuyến (F-10, Mục 4.6): đọc đúng gói hồ sơ đã niêm phong, 10 khung/giây, tốc độ 0,1–10 lần.
// Bản đồ, chỉ tiêu đường truyền điều khiển, độ cao, tốc độ, sự kiện, thời tiết trên một trục thời gian.
import { accessToken, init, login, logout } from "./auth.js";

const main = document.getElementById("main");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const tz = { timeZone: "Asia/Ho_Chi_Minh", hour12: false };
const SPEEDS = [0.1, 0.25, 0.5, 1, 2, 5, 10];
const C2 = { ok: "tốt", degraded: "suy giảm", lost: "mất" };
function toast(msg) { const d = document.createElement("div"); d.textContent = msg; document.getElementById("toast").append(d); setTimeout(() => d.remove(), 5000); }

async function api(path) {
  const tok = await accessToken();
  if (!tok) { await login(); throw new Error("cần đăng nhập"); }
  const r = await fetch(path, { headers: { Authorization: `Bearer ${tok}` } });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(data?.detail || `lỗi ${r.status}`);
  return data;
}

let P, blocks = [], line = null, R = null, t0ms = 0, cur = 0, playing = false, speed = 1, last = 0, trackPts = [];
window.__b1Replay = {};  // số đo cho kiểm thử trình duyệt: thời gian mở, khung đã vẽ

function projection(geoms) {
  const pts = geoms.flatMap((g) => g.type === "Polygon" ? g.coordinates[0] : g.coordinates);
  const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
  const lat0 = (Math.min(...lats) + Math.max(...lats)) / 2, k = Math.cos(lat0 * Math.PI / 180);
  const minX = Math.min(...lons) * k, maxY = Math.max(...lats);
  const w = (Math.max(...lons) - Math.min(...lons)) * k, h = maxY - Math.min(...lats);
  const s = 560 / Math.max(w, h), pad = 24;
  return { f: (lon, lat) => [pad + (lon * k - minX) * s, pad + (maxY - lat) * s], mPerUnit: 111_320 / s, W: w * s + 2 * pad, H: h * s + 2 * pad };
}

const clock = (i) => new Date(t0ms + i * 100).toLocaleTimeString("vi-VN", tz) + "." + String((t0ms + i * 100) % 1000).padStart(3, "0").slice(0, 1);
const fmt = (v, d = 0, u = "") => v == null ? "—" : `${v.toFixed(d)}${u}`;

function drawMap() {
  const S = R.series;
  const geoms = [...blocks.map((b) => b.geometry), line.geometry];
  const own = S.lon.map((x, i) => [x, S.lat[i]]).filter((p) => p[0] != null);
  if (own.length) geoms.push({ type: "LineString", coordinates: own });
  P = projection(geoms);
  const d = (ring, close) => ring.map((p, i) => `${i ? "L" : "M"}${P.f(p[0], p[1]).map((v) => v.toFixed(1)).join(",")}`).join("") + (close ? "Z" : "");
  const band = (m) => (m / P.mPerUnit).toFixed(2);
  trackPts = S.lon.map((x, i) => x == null ? null : P.f(x, S.lat[i]));
  const evs = R.events.map((e) => { const i = Math.min(R.n - 1, Math.max(0, Math.round(e.t_ms / 100))); const p = trackPts[i];
    return p ? `<circle class="evpt ${e.severity}" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="4"><title>${esc(e.label)}</title></circle>` : ""; }).join("");
  document.getElementById("mapwrap").innerHTML = `<svg id="map" viewBox="0 0 ${P.W.toFixed(0)} ${P.H.toFixed(0)}" role="img" aria-label="Bản đồ phát lại">
    ${blocks.map((b) => `<path class="blk" data-status="inactive" d="${d(b.geometry.coordinates[0], true)}"><title>${esc(b.name)}</title></path>`).join("")}
    <path class="band contingency" stroke-width="${band(2 * line.properties.contingency_half_width_m)}" d="${d(line.geometry.coordinates)}"/>
    <path class="band normal" stroke-width="${band(2 * line.properties.normal_half_width_m)}" d="${d(line.geometry.coordinates)}"/>
    <path class="centerline" d="${d(line.geometry.coordinates)}"/>
    <polyline class="trk" points="${trackPts.filter(Boolean).map((p) => p.map((v) => v.toFixed(1)).join(",")).join(" ")}"/>
    <polyline class="trk done" id="done" points=""/>${evs}<g id="ac"></g></svg>`;
}

function chart(id, keys, title, unit) {
  const S = R.series, vals = keys.flatMap((k) => S[k].filter((v) => v != null));
  const el = document.getElementById(id);
  if (!vals.length) { el.outerHTML = `<p class="muted" id="${id}">${esc(title)}: không có dữ liệu trong gói.</p>`; return; }
  const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1, W = 1000, H = 70;
  const y = (v) => (H - 4 - (v - lo) / span * (H - 8)).toFixed(1), x = (i) => (i / Math.max(1, R.n - 1) * W).toFixed(1);
  const step = Math.max(1, Math.floor(R.n / 1500));
  const path = (k) => { let s = "", pen = false; for (let i = 0; i < R.n; i += step) { const v = S[k][i];
    if (v == null) { pen = false; continue; } s += `${pen ? "L" : "M"}${x(i)},${y(v)}`; pen = true; } return s; };
  const gaps = []; for (let i = 0; i < R.n; i++) if (S.gap[i] && (i === 0 || !S.gap[i - 1])) { let j = i; while (j < R.n && S.gap[j]) j++; gaps.push([i, j]); }
  el.innerHTML = `<title>${esc(title)} (${esc(unit)}), ${lo.toFixed(1)}–${hi.toFixed(1)}</title>
    ${gaps.map(([a, b]) => `<rect class="gap" x="${x(a)}" width="${(x(b) - x(a)).toFixed(1)}" y="0" height="${H}"/>`).join("")}
    ${R.events.map((e) => `<line class="ev" x1="${x(e.t_ms / 100)}" x2="${x(e.t_ms / 100)}" y1="0" y2="${H}"/>`).join("")}
    ${keys.map((k, n) => `<path class="${n ? "ln2" : "ln"}" d="${path(k)}"/>`).join("")}
    <line class="cur" id="${id}-cur" x1="0" x2="0" y1="0" y2="${H}"/>`;
  el.setAttribute("viewBox", `0 0 ${W} ${H}`); el.setAttribute("preserveAspectRatio", "none");
}

function frame(i) {
  const S = R.series;
  i = Math.max(0, Math.min(R.n - 1, i));
  const p = trackPts[i];
  document.getElementById("ac").innerHTML = p ? `<g class="ac ${S.gap[i] ? "stale" : ""}" transform="translate(${p[0].toFixed(1)},${p[1].toFixed(1)})">
    <path transform="rotate(${S.track[i] || 0})" d="M0,-9L6,7L0,3L-6,7Z"/></g>` : "";
  document.getElementById("done").setAttribute("points", trackPts.slice(0, i + 1).filter(Boolean).filter((_, k, a) => k % Math.max(1, Math.floor(a.length / 800)) === 0 || k === a.length - 1)
    .map((q) => q.map((v) => v.toFixed(1)).join(",")).join(" "));
  const mode = R.dict.mode[S.mode[i]], c2 = R.dict.c2_state[S.c2_state[i]];
  document.getElementById("read").innerHTML = [
    ["Giờ (UTC+7)", clock(i)], ["Độ cao so mặt đất", fmt(S.alt_agl[i], 0, " m")], ["Độ cao so mực nước biển", fmt(S.alt_amsl[i], 0, " m")],
    ["Tốc độ ngang", fmt(S.gs[i], 1, " m/s")], ["Tốc độ đứng", fmt(S.vs[i], 1, " m/s")], ["Hướng", fmt(S.track[i], 0, "°")],
    ["Chế độ", esc(mode)], ["Động cơ", S.armed[i] ? "bật" : "tắt"], ["Pin", fmt(S.battery[i], 0, "%")],
    ["Đường truyền", esc(C2[c2] || c2)], ["RSSI", fmt(S.c2_rssi[i], 0, " dBm")], ["Chất lượng", fmt(S.c2_quality[i], 0, "%")],
    ["Dữ liệu", S.gap[i] ? "<span style='color:#c0392b'>khoảng trống</span>" : "có mẫu"],
  ].map(([k, v]) => `<div>${k}<b>${v}</b></div>`).join("");
  for (const id of ["ch-alt", "ch-gs", "ch-c2"]) {
    const c = document.getElementById(`${id}-cur`); if (c) { const x = (i / Math.max(1, R.n - 1) * 1000).toFixed(1); c.setAttribute("x1", x); c.setAttribute("x2", x); }
  }
  const sl = document.getElementById("pos"); if (+sl.value !== i) sl.value = i;
  document.getElementById("clock").textContent = `${clock(i)} · ${(i / 10).toFixed(1)} / ${(R.duration_s).toFixed(1)} s`;
  const tms = i * 100;
  document.querySelectorAll("#evs button").forEach((b) => b.classList.toggle("past", +b.dataset.t <= tms));
  const w = R.weather.filter((x) => x.t_ms <= tms).slice(-5);
  document.getElementById("wx").innerHTML = w.length ? w.map((x) => `<div>${esc(x.station_id)}: ${esc(Object.entries(x.data).filter(([, v]) => typeof v !== "object").slice(0, 6).map(([k, v]) => `${k} ${v}`).join(", "))}</div>`).join("")
    : `<p class="muted">Chưa có bản ghi thời tiết tới thời điểm này.</p>`;
  window.__b1Replay.frames = (window.__b1Replay.frames || 0) + 1;
  window.__b1Replay.index = i;
}

function loop(ts) {
  if (!playing) return;
  if (last) cur += (ts - last) / 100 * speed;
  last = ts;
  if (cur >= R.n - 1) { cur = R.n - 1; playing = false; document.getElementById("play").textContent = "Phát"; }
  frame(Math.floor(cur));
  if (playing) requestAnimationFrame(loop);
}

async function open(recordId) {
  const t = performance.now();
  main.querySelector("#rp").innerHTML = `<p class="muted">Đang mở gói…</p>`;
  R = await api(`/v1/records/${recordId}/replay`);
  window.__b1Replay = { open_ms: Math.round(performance.now() - t), server_open_ms: R.open_ms, n: R.n, record_id: R.record_id };
  t0ms = Date.parse(R.t0);
  cur = 0; playing = false;
  if (!R.n) { main.querySelector("#rp").innerHTML = `<div class="alert">Gói không có mẫu telemetry.</div>`; return; }
  main.querySelector("#rp").innerHTML = `<div class="opsgrid replay"><section class="card mapcard"><div id="mapwrap"></div>
      <div class="rp-bar"><button class="primary" id="play">Phát</button>
        <label>Tốc độ <select id="speed">${SPEEDS.map((s) => `<option value="${s}" ${s === 1 ? "selected" : ""}>${String(s).replace(".", ",")}×</option>`).join("")}</select></label>
        <input type="range" id="pos" min="0" max="${R.n - 1}" value="0" aria-label="Vị trí phát lại"><output id="clock"></output></div>
      <div class="rp-read" id="read"></div>
      <p class="seal muted">Đọc từ gói ${esc(R.request_ref || "")} phiên bản ${R.version}, SHA-256 ${esc(R.sha256)}. ${R.samples} mẫu gốc, lấy mẫu lại ${R.rate_hz} Hz;
        vùng xám là khoảng không có mẫu quá 2 giây. Mở trong ${window.__b1Replay.open_ms} ms${R.open_ms >= 1 ? ` (B1 đọc gói, kiểm mã băm, dựng ${R.open_ms} ms)` : " (gói đã có trong bộ nhớ của B1)"}.</p></section>
    <section><div class="card"><h2 style="margin-top:0">Chỉ tiêu theo thời gian</h2>
        <small>Độ cao so với mặt đất (m)</small><svg class="rp-chart" id="ch-alt"></svg>
        <small>Tốc độ ngang (m/s)</small><svg class="rp-chart" id="ch-gs"></svg>
        <small>Đường truyền điều khiển: chất lượng (%) xanh, RSSI (dBm) cam</small><svg class="rp-chart" id="ch-c2"></svg></div>
      <div class="card"><h2 style="margin-top:0">Sự kiện (${R.events.length})</h2><div class="evlist" id="evs">${R.events.length ? R.events.map((e) =>
        `<button data-t="${e.t_ms}"><span class="sev-${e.severity}">${(e.t_ms / 1000).toFixed(1)} s</span> ${esc(e.label)}</button>`).join("") : `<p class="muted">Không có sự kiện.</p>`}</div></div>
      <div class="card"><h2 style="margin-top:0">Thời tiết tại trạm</h2><div id="wx" style="font-size:13px"></div></div>
      <div class="card"><h2 style="margin-top:0">Giới hạn phép đo</h2><ul style="font-size:13px">${R.limitations.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div></section></div>`;
  drawMap();
  chart("ch-alt", ["alt_agl"], "Độ cao so với mặt đất", "m");
  chart("ch-gs", ["gs"], "Tốc độ ngang", "m/s");
  chart("ch-c2", ["c2_quality", "c2_rssi"], "Đường truyền điều khiển", "%, dBm");
  frame(0);
  document.getElementById("play").addEventListener("click", (ev) => {
    playing = !playing; ev.target.textContent = playing ? "Dừng" : "Phát";
    if (playing) { if (cur >= R.n - 1) cur = 0; last = 0; requestAnimationFrame(loop); }
  });
  document.getElementById("speed").addEventListener("change", (ev) => { speed = +ev.target.value; });
  document.getElementById("pos").addEventListener("input", (ev) => { cur = +ev.target.value; frame(cur); });
  document.getElementById("evs").addEventListener("click", (ev) => {
    const b = ev.target.closest("button"); if (!b) return; cur = Math.round(+b.dataset.t / 100); frame(cur);
  });
}

async function start() {
  const d = await (await fetch("/v1/disclaimers")).json();
  document.getElementById("disclaimers").innerHTML = `<ul>${d.items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  if (!(await init())) {
    main.innerHTML = `<div class="login card"><h1>Phát lại</h1><p>Dành cho cán bộ bộ phận quản lý hành lang và cơ quan quản lý.</p><button class="primary" id="lg">Đăng nhập</button><p><a href="/">Chọn vai trò khác</a></p></div>`;
    document.getElementById("lg").addEventListener("click", login);
    return;
  }
  const me = await api("/v1/me");
  document.getElementById("who").innerHTML = `<span>${esc(me.display_name)}</span><button id="lo">Đăng xuất</button>`;
  document.getElementById("lo").addEventListener("click", logout);
  const [geo, cl, recs] = await Promise.all([api("/v1/airspace/blocks"), api("/v1/surveillance/centerline"), api("/v1/records?limit=100")]);
  blocks = geo.items; line = cl;
  main.innerHTML = `<div class="card"><h2 style="margin-top:0">Chọn chuyến</h2>${recs.items.length ? `<table class="recs"><tr><th>Chuyến</th><th>UAS ID</th><th>Bắt đầu (UTC+7)</th><th>Thời lượng</th><th>Mẫu</th><th>Gói</th><th></th></tr>
      ${recs.items.map((r) => `<tr><td>${esc(r.request_ref || r.flight_id.slice(0, 8))}</td><td>${esc(r.uas_id || "")}</td>
        <td>${r.window_start ? new Date(r.window_start).toLocaleString("vi-VN", tz) : "—"}</td><td>${r.duration_s != null ? (r.duration_s / 60).toFixed(1) + " phút" : "—"}</td>
        <td>${r.sample_count}</td><td>v${r.version} <small class="muted">${esc(r.sha256.slice(0, 12))}…</small></td>
        <td><button class="sm" data-open="${r.id}">Phát lại</button></td></tr>`).join("")}</table>` : `<p class="muted">Chưa có gói hồ sơ nào. B1 tự lập gói sau khi chuyến hạ cánh.</p>`}</div><div id="rp"></div>`;
  main.addEventListener("click", (ev) => {
    const id = ev.target.dataset.open; if (!id) return;
    history.replaceState(null, "", `?record=${id}`);
    open(id).catch((e) => toast(e.message));
  });
  const q = new URLSearchParams(location.search);
  if (q.get("record")) await open(q.get("record"));
  else if (q.get("flight")) { const r = recs.items.find((x) => x.flight_id === q.get("flight")); if (r) await open(r.id); else toast("Chuyến chưa có gói hồ sơ."); }
}

start().catch((e) => { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; });
