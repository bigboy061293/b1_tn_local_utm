// Bản đồ trực tiếp (F-05) và cảnh báo (F-06): chuyến đang bay, vết ADS-B, Broadcast Remote ID, trạng thái trạm, cảnh báo.
// Vẽ SVG từ hình học khối, không cần nền bản đồ ngoài. Đọc luồng SSE /v1/live/stream: cảnh báo đến ngay, vị trí 5 lần/giây.
import { accessToken, init, login, logout } from "./auth.js";
import { errorText } from "./forms.js";
import { shareMe } from "./roles.js";
import { mountControl } from "./control.js";
import { COAST_S, PREDICT_S, Trails, labelLines, offset, trackState } from "./tracks.js";
import { mountBoard } from "./widgets.js";

const main = document.getElementById("main");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hhmmss = (t) => t ? new Date(t).toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false }) : "—";
const SEV = { critical: ["Nguy cấp", "bad"], warning: ["Cảnh báo", "warn"], info: ["Thông tin", ""] };
const KIND = { LATERAL_DEVIATION: "Lệch tuyến", BOUNDARY: "Vượt ranh", CEILING: "Vượt trần", C2_LINK: "Đường truyền điều khiển",
  LOW_BATTERY: "Năng lượng", SAFETY_FLAG: "Cờ an toàn", TELEMETRY_STALE: "Mất telemetry", HANDOVER: "Chuyển vùng phủ",
  RID_MISMATCH: "Remote ID lệch", RID_UNKNOWN: "Remote ID lạ", TRAFFIC: "Tàu bay có người lái", STATION: "Trạm RIS",
  GEOFENCE_NEAR: "Sắp chạm ranh", COMMAND_UNACKED: "Lệnh chưa xác nhận", COMMAND_NOT_EXECUTED: "Lệnh chưa thi hành",
  COMMAND_REJECTED: "Lệnh bị từ chối", TAKEOFF_WHILE_STOPPED: "Cất cánh khi đã dừng", INCIDENT_REPORT_DUE: "Hạn báo cáo sự cố",
  STATION_POLICY: "Trạm chưa áp cắt giảm", SEGMENT_DEGRADED: "Chặng suy giảm", TEST_REPORT_DUE: "Hạn ký báo cáo bay thử",
  BACKUP: "Sao lưu" };
const LEVEL = { L0: ["Bình thường", "ok"], L1: ["L1 4G/5G", "warn"], L2: ["L2 mất trạm", "bad"], L4: ["L4 lưu điện", "warn"], unknown: ["Chưa có dữ liệu", ""] };
function toast(msg) { const d = document.createElement("div"); d.textContent = msg; document.getElementById("toast").append(d); setTimeout(() => d.remove(), 5000); }

async function api(path, opts = {}) {
  const tok = await accessToken();
  if (!tok) { await login(); throw new Error("cần đăng nhập"); }
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
                                body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(errorText(data?.detail, r.status));
  return data;
}

let me, canAck = false, ctl = null, P, blocks = [], line = null, live = { flights: [], adsb: [], rid: [], stations: [] };
const alerts = new Map();   // id -> cảnh báo đang mở
const trails = new Trails();
// Cửa sổ tách riêng: /ops/live?w=<widget>. Các cửa sổ cùng phiên trao đổi qua BroadcastChannel:
// chọn chuyến, widget nào đang tách, yêu cầu đưa về.
const ONLY = new URLSearchParams(location.search).get("w");
const POPKEY = "b1.ops.live.popped";
const chan = "BroadcastChannel" in window ? new BroadcastChannel("b1-ops-live") : null;
const popped = new Set();
let hoverId = null, selId = null; // chuyến đang trỏ chuột, chuyến đang chọn (nhãn mở rộng, tô sáng)
window.__b1AlertLatency = []; // ms từ giờ nguồn và từ lúc B1 nhận tới lúc hiện trên màn hình (đo bằng Playwright)

function projection(geoms) {
  const pts = geoms.flatMap((g) => g.type === "Polygon" ? g.coordinates[0] : g.coordinates);
  const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
  const lat0 = (Math.min(...lats) + Math.max(...lats)) / 2, k = Math.cos(lat0 * Math.PI / 180);
  const minX = Math.min(...lons) * k, maxY = Math.max(...lats);
  const w = (Math.max(...lons) - Math.min(...lons)) * k, h = maxY - Math.min(...lats);
  const s = 560 / Math.max(w, h), pad = 24;
  return { f: (lon, lat) => [pad + (lon * k - minX) * s, pad + (maxY - lat) * s], mPerUnit: 111_320 / s, W: w * s + 2 * pad, H: h * s + 2 * pad };
}

function base() {
  P = projection([...blocks.map((b) => b.geometry), line.geometry]);
  const d = (ring, close) => ring.map((p, i) => `${i ? "L" : "M"}${P.f(p[0], p[1]).map((v) => v.toFixed(1)).join(",")}`).join("") + (close ? "Z" : "");
  const band = (m) => (m / P.mPerUnit).toFixed(2);
  document.getElementById("mapwrap").innerHTML = `<svg id="map" viewBox="0 0 ${P.W.toFixed(0)} ${P.H.toFixed(0)}" role="img" aria-label="Bản đồ trực tiếp">
    ${blocks.map((b) => `<path class="blk" data-status="${b.status}" d="${d(b.geometry.coordinates[0], true)}"><title>${esc(b.name)}</title></path>`).join("")}
    <path class="band contingency" stroke-width="${band(2 * line.properties.contingency_half_width_m)}" d="${d(line.geometry.coordinates)}"/>
    <path class="band normal" stroke-width="${band(2 * line.properties.normal_half_width_m)}" d="${d(line.geometry.coordinates)}"/>
    <path class="centerline" d="${d(line.geometry.coordinates)}"/>
    <g id="stations"></g><g id="tracks"></g><g id="flights"></g></svg>`;
  view = { x: 0, y: 0, w: P.W, h: P.H };
  bindZoom(document.getElementById("map"));
}

// Phóng to, kéo bản đồ: lăn chuột quanh con trỏ, kéo để dịch, nhấp đúp hoặc nút "Toàn tuyến" để về toàn hành lang.
// Ký hiệu và nhãn giữ cỡ trên màn hình; vệt và vector dự báo dài ra theo tỷ lệ, nên phóng to mới thấy rõ xu hướng.
let view = null, dragged = false, board = null;
// Đơn vị bản đồ trên một điểm ảnh màn hình; SVG giữ tỷ lệ (meet) nên lấy chiều bị giới hạn.
const unitsPerPx = (svg) => Math.max(view.w / (svg.clientWidth || view.w), view.h / (svg.clientHeight || view.h));
const zs = () => view.w / P.W;
function setView(v) {
  const w = Math.min(Math.max(v.w, P.W / 60), P.W), h = w * P.H / P.W;
  view = { w, h, x: Math.min(Math.max(v.x, 0), P.W - w), y: Math.min(Math.max(v.y, 0), P.H - h) };
  document.getElementById("map").setAttribute("viewBox", `${view.x.toFixed(1)} ${view.y.toFixed(1)} ${view.w.toFixed(1)} ${view.h.toFixed(1)}`);
  const z = document.getElementById("zoomlvl"); if (z) z.textContent = `×${(1 / zs()).toFixed(1).replace(".", ",")}`;
  drawLive();
}
function zoomAt(f, ux, uy) {
  const w = view.w * f;
  setView({ w, x: ux - (ux - view.x) * (w / view.w), y: uy - (uy - view.y) * (w / view.w) });
}
function bindZoom(svg) {
  const toUser = (e) => { const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse()); return [p.x, p.y]; };
  svg.addEventListener("wheel", (e) => { e.preventDefault(); zoomAt(e.deltaY > 0 ? 1.25 : 0.8, ...toUser(e)); }, { passive: false });
  let start = null;
  svg.addEventListener("pointerdown", (e) => { start = { cx: e.clientX, cy: e.clientY, v: { ...view }, u: unitsPerPx(svg) }; dragged = false; });
  svg.addEventListener("pointermove", (e) => {
    if (!start || !(e.buttons & 1)) return;
    const dx = e.clientX - start.cx, dy = e.clientY - start.cy;
    if (!dragged && Math.hypot(dx, dy) < 4) return;
    dragged = true;
    const u = start.u;
    setView({ ...start.v, x: start.v.x - dx * u, y: start.v.y - dy * u });
  });
  addEventListener("pointerup", () => { start = null; });
  svg.addEventListener("dblclick", () => setView({ x: 0, y: 0, w: P.W }));
}

// Báo động: cảnh báo nguy cấp chưa xác nhận. Nhấp nháy trên bản đồ và trong danh sách đến khi có người xác nhận.
const isAlarm = (a) => a.severity === "critical" && a.state === "open";

// Một chuyến trên bản đồ: vệt lịch sử, vector dự báo, ký hiệu theo trạng thái vết, đường dẫn và nhãn mục tiêu.
// Chống chồng nhãn đơn giản: thử các vị trí quanh ký hiệu (bốn góc, ba khoảng cách), chọn vị trí nằm trong bản đồ
// đè ít nhất lên nhãn và ký hiệu đã đặt; vị trí gần ký hiệu được ưu tiên khi bằng nhau.
function placeLabel(sx, sy, w, h, k, placed) {
  const cands = [];
  for (const d of [16, 44, 80].map((v) => v * k)) cands.push([sx + d, sy - d - h], [sx - d - w, sy - d - h], [sx + d, sy + d], [sx - d - w, sy + d]);
  const inside = ([x, y]) => x >= view.x && y >= view.y && x + w <= view.x + view.w && y + h <= view.y + view.h;
  const ov = ([x, y]) => placed.reduce((s, r) => s + Math.max(0, Math.min(x + w, r.x + r.w) - Math.max(x, r.x)) * Math.max(0, Math.min(y + h, r.y + r.h) - Math.max(y, r.y)), 0);
  let best = null, bestCost = Infinity;
  cands.forEach((c, i) => { const cost = (inside(c) ? 0 : 1e9) + ov(c) + i; if (cost < bestCost) { best = c; bestCost = cost; } });
  placed.push({ x: best[0], y: best[1], w, h });
  return best;
}

function drawFlight(f, placed, k) {
  const sc = zs(), predict = +(localStorage.getItem("b1.ops.vector_s") || PREDICT_S);
  const st = trackState(f), id = f.flight_id;
  const [x, y] = P.f(f.lon, f.lat);
  const open = [...alerts.values()].filter((a) => a.flight_id === id);
  const bad = open.some((a) => a.severity === "critical"), alarm = open.some(isAlarm);
  const pt = (lon, lat) => P.f(lon, lat).map((v) => v.toFixed(1)).join(",");
  const gs = f.ground_speed || 0;
  let parts = "", sx = x, sy = y;
  const tr = trails.get(id, f);
  if (tr.length) parts += `<g class="trail">${tr.map((p, i) => { const [px, py] = P.f(p.lon, p.lat);
    return `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="${(2.6 * sc).toFixed(2)}" style="opacity:${(0.25 + 0.6 * (i + 1) / tr.length).toFixed(2)}"/>`; }).join("")}</g>`;
  if (st === "live") {
    if (gs > 0.5) {
      const e = offset(f.lon, f.lat, f.track, gs * predict), [ex, ey] = P.f(...e);
      parts += `<path class="vec" d="M${pt(f.lon, f.lat)}L${pt(...e)}"/>`;
      placed.push({ x: Math.min(x, ex), y: Math.min(y, ey), w: Math.abs(ex - x) || 1, h: Math.abs(ey - y) || 1 }); // nhãn tránh vector dự báo
    }
    parts += `<path class="sym" transform="translate(${x.toFixed(1)},${y.toFixed(1)}) rotate(${f.track || 0}) scale(${sc.toFixed(4)})" d="M0,-9L6,7L0,3L-6,7Z"/>`;
  } else if (st === "coast") {
    // Ngoại suy từ mẫu cuối theo hướng và tốc độ; vòng bất định lớn dần theo thời gian mất mẫu.
    const e = offset(f.lon, f.lat, f.track, gs * f.age_s);
    [sx, sy] = P.f(...e);
    const r = (20 + gs * (f.age_s - COAST_S)) / P.mPerUnit;
    parts += `<path class="coastln" d="M${pt(f.lon, f.lat)}L${pt(...e)}"/><circle class="unc" cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="${Math.max(r, 4 * sc).toFixed(2)}"/>
      <path class="xsym" transform="translate(${sx.toFixed(1)},${sy.toFixed(1)}) scale(${sc.toFixed(4)})" d="M-6,-6L6,6M6,-6L-6,6"/>`;
  } else {
    parts += `<rect class="lostsym" x="${(x - 6 * sc).toFixed(2)}" y="${(y - 6 * sc).toFixed(2)}" width="${(12 * sc).toFixed(2)}" height="${(12 * sc).toFixed(2)}"/>`;
  }
  if (id === selId) parts += `<circle class="selring" cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="${(14 * sc).toFixed(2)}"/>`;
  const lines = labelLines(f, id === hoverId || id === selId);
  const fs = 11 * k, lh = 14 * k, w = 12 * k + 6.4 * k * Math.max(...lines.map((l) => l.length)), h = 6 * k + lh * lines.length;
  const [lx, ly] = placeLabel(sx, sy, w, h, k, placed);
  const ex = Math.min(Math.max(sx, lx), lx + w), ey = Math.min(Math.max(sy, ly), ly + h);
  parts += `<line class="leader" x1="${sx.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}"/>
    <g class="lbl" style="font-size:${fs.toFixed(2)}px"><rect x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="${(3 * k).toFixed(1)}"/>
    ${lines.map((l, i) => `<text x="${(lx + 6 * k).toFixed(1)}" y="${(ly + 3 * k + lh * (i + 0.8)).toFixed(1)}"${i === 0 ? ' class="id"' : ""}>${esc(l)}</text>`).join("")}</g>`;
  return `<g class="ac ${f.conformance} ${bad ? "alarm" : ""} ${alarm ? "blink" : ""} ${st !== "live" ? "stale" : ""} ${id === selId ? "sel" : ""}" data-flight="${id}" data-track="${st}">
    ${parts}<title>${esc(f.uas_id)}: Km ${f.km}, lệch ${f.lateral_m} m, ${f.alt_agl != null ? Math.round(f.alt_agl) + " m so với mặt đất" : ""}, mẫu cách ${f.age_s} s</title></g>`;
}

function setPhoneView(v) {
  document.getElementById("board").dataset.view = v;
  document.querySelectorAll(".phoneview [data-view]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === v)));
  drawAlarmBar();
  if (v === "map" && P) drawLive();
}

// Điện thoại: báo động nguy cấp chưa xác nhận ghim ở đáy màn hình khi người trực đang xem khung khác khung cảnh báo.
function drawAlarmBar() {
  const bar = document.getElementById("alarmbar"); if (!bar) return;
  const open = [...alerts.values()].filter(isAlarm).sort((x, y) => y.raised_at.localeCompare(x.raised_at));
  const c = document.getElementById("acount"); if (c) c.textContent = alerts.size ? String(alerts.size) : "";
  const view = document.getElementById("board")?.dataset.view;
  bar.hidden = !open.length || view === "alerts";
  if (bar.hidden) return;
  const a = open[0], f = live.flights.find((x) => x.flight_id === a.flight_id);
  bar.innerHTML = `<div><strong>${open.length > 1 ? `${open.length} báo động · ` : ""}${esc(KIND[a.kind] || a.kind)}</strong>
    <small>${esc(f ? (f.request_ref || f.uas_id) : "")} ${esc(a.message)}</small></div>
    <div class="row">${canAck ? `<button data-ack="${a.id}">Xác nhận</button>` : ""}<button data-goview="alerts">Xem</button></div>`;
}

function select(id, fromPeer = false) {
  selId = fromPeer ? id : id && id !== selId ? id : null;
  drawLive(); drawAlerts();
  if (!fromPeer) chan?.postMessage({ type: "select", id: selId });
  // Điện thoại: chọn chuyến từ cảnh báo hoặc bảng chuyến thì chuyển sang bản đồ để thấy vị trí.
  if (!fromPeer && selId && matchMedia("(max-width: 760px)").matches && document.getElementById("board")?.dataset.view !== "map") setPhoneView("map");
}

function popOut(id) {
  const big = id === "map" || id === "control";
  const win = window.open(`/ops/live?w=${encodeURIComponent(id)}`, `b1-live-${id}`,
    `popup,width=${big ? 1100 : 640},height=${big ? 800 : 720}`);
  if (!win) { toast("Trình duyệt đã chặn cửa sổ mới. Hãy cho phép cửa sổ bật lên cho trang này."); return; }
  win.focus();
  markPopped(id, true);
}
function markPopped(id, on) {
  if (on) popped.add(id); else popped.delete(id);
  localStorage.setItem(POPKEY, JSON.stringify([...popped]));
  board?.setPopped(id, on);
}
function returnWidget(id) {
  chan?.postMessage({ type: "return", id });
  markPopped(id, false);
}
// Âm thanh chỉ kêu ở một cửa sổ: cửa sổ đang giữ widget cảnh báo.
const beepHere = () => ONLY ? ONLY === "alerts" : !popped.has("alerts");
chan && (chan.onmessage = ({ data: m }) => {
  if (m.type === "select") select(m.id, true);
  else if (!ONLY && m.type === "popped") markPopped(m.id, true);
  else if (!ONLY && m.type === "returned") markPopped(m.id, false);
  else if (ONLY && m.type === "return" && m.id === ONLY) window.close();
  else if (ONLY && m.type === "ping") chan.postMessage({ type: "popped", id: ONLY });
});

// Âm thanh báo động: mỗi nhóm một mẫu tiếng ngắt quãng, lặp mỗi 4 giây khi còn báo động chưa xác nhận.
// Trình duyệt chỉ cho phát âm thanh sau một thao tác của người dùng, nên người trực bật bằng nút.
const TONE = { geo: [[880, .12], [0, .08], [880, .12], [0, .08], [880, .12]], link: [[520, .35], [0, .15], [520, .35]],
               traffic: [[660, .15], [990, .15], [660, .15], [990, .15]], other: [[740, .25]] };
const toneOf = (k) => /^(LATERAL_DEVIATION|BOUNDARY|CEILING|GEOFENCE_NEAR)$/.test(k) ? "geo"
  : /^(TELEMETRY_STALE|C2_LINK|STATION|SEGMENT_DEGRADED)$/.test(k) ? "link" : /^(TRAFFIC|RID_UNKNOWN|RID_MISMATCH)$/.test(k) ? "traffic" : "other";
let audio = null, soundOn = localStorage.getItem("b1.ops.sound") === "on";
function beep(name) {
  if (!audio) return;
  let t = audio.currentTime + 0.02;
  for (const [hz, d] of TONE[name]) {
    if (hz) {
      const o = audio.createOscillator(), g = audio.createGain();
      o.type = "square"; o.frequency.value = hz; g.gain.value = 0.06;
      o.connect(g).connect(audio.destination); o.start(t); o.stop(t + d);
    }
    t += d;
  }
}
function unlockAudio() {
  if (!soundOn) return;
  audio = audio || new AudioContext();
  if (audio.state === "suspended") audio.resume();
}
setInterval(() => {
  if (!soundOn || !audio || !beepHere()) return;
  const a = [...alerts.values()].filter(isAlarm).sort((x, y) => y.raised_at.localeCompare(x.raised_at))[0];
  if (a) beep(toneOf(a.kind));
}, 4000);
function drawSoundBtn() {
  const b = document.getElementById("snd");
  if (b) { b.textContent = soundOn ? "Âm thanh: bật" : "Âm thanh: tắt"; b.setAttribute("aria-pressed", String(soundOn)); }
}

// Nền tối cho phòng trực và màn hình lớn; lưu lựa chọn trên máy.
function applyTheme(dark) {
  document.body.classList.toggle("dark", dark);
  const b = document.getElementById("thm");
  if (b) { b.textContent = dark ? "Nền sáng" : "Nền tối"; b.setAttribute("aria-pressed", String(dark)); }
}

function drawLive() {
  if (!P) return;
  const sc = zs();
  document.getElementById("stations").innerHTML = live.stations.filter((s) => s.lon != null).map((s) => {
    const [x, y] = P.f(s.lon, s.lat);
    return `<g class="stn" data-level="${s.level}" transform="translate(${x.toFixed(1)},${y.toFixed(1)}) scale(${sc.toFixed(4)})"><rect x="-5" y="-5" width="10" height="10"/><text x="8" y="4">${esc(s.station_id)}</text>
      <title>${esc(s.station_id)}: ${esc((LEVEL[s.level] || [s.level])[0])}</title></g>`;
  }).join("");
  document.getElementById("tracks").innerHTML = [
    ...live.adsb.map((t) => { const [x, y] = P.f(t.lon, t.lat); const r = t.uncertainty_m / P.mPerUnit / sc;
      return `<g class="adsb ${t.status}" transform="translate(${x.toFixed(1)},${y.toFixed(1)}) scale(${sc.toFixed(4)})">${r > 1 ? `<circle class="unc" r="${r.toFixed(1)}"/>` : ""}
        <path d="M0,-6L6,0L0,6L-6,0Z"/><text x="8" y="-6">${esc(t.callsign || t.key)} ${t.alt != null ? Math.round(t.alt) + " m" : ""}</text>
        <title>ADS-B ${esc(t.key)} ${esc(t.callsign || "")}; ${t.stations.length} trạm thu: ${esc(t.stations.join(", "))}; ${t.age_s} giây trước</title></g>`; }),
    ...live.rid.filter((t) => !t.flight_id).map((t) => { const [x, y] = P.f(t.lon, t.lat);
      return `<g class="rid" transform="translate(${x.toFixed(1)},${y.toFixed(1)}) scale(${sc.toFixed(4)})"><circle r="3.5"/><text x="6" y="12">${esc(t.key)}</text></g>`; }),
  ].join("");
  // Nhãn đặt lần lượt, chuyến đang chọn và chuyến có báo động trước, để các chuyến này được chỗ đẹp nhất.
  const svg = document.getElementById("map"), k = unitsPerPx(svg), placed = [];
  const pri = (f) => (f.flight_id === selId ? 4 : 0) + ([...alerts.values()].some((a) => a.flight_id === f.flight_id && isAlarm(a)) ? 2 : 0);
  for (const f of live.flights) if (f.lon != null) { const [x, y] = P.f(f.lon, f.lat); placed.push({ x: x - 8 * k, y: y - 8 * k, w: 16 * k, h: 16 * k }); }
  document.getElementById("flights").innerHTML = live.flights.filter((f) => f.lon != null).sort((a, b) => pri(b) - pri(a))
    .map((f) => drawFlight(f, placed, k)).reverse().join("");
  document.getElementById("flt").innerHTML = live.flights.length ? `<table><tr><th>Chuyến</th><th>Km</th><th>Lệch</th><th>Độ cao</th><th>Pin</th><th>Đường truyền</th><th>Trạm</th><th>Mẫu</th>${ctl?.canStop ? "<th></th>" : ""}</tr>
    ${live.flights.map((f) => `<tr class="${f.conformance === "nonconforming" ? "nc" : ""} ${f.flight_id === selId ? "sel" : ""}" data-flight="${f.flight_id}"><td>${esc(f.request_ref || "")}<br><small>${esc(f.uas_id)}</small></td><td>${f.km.toFixed(2)}</td>
      <td>${Math.round(f.lateral_m)} m</td><td>${f.alt_agl != null ? Math.round(f.alt_agl) : "—"} m</td><td>${f.battery_pct != null ? Math.round(f.battery_pct) + "%" : "—"}</td>
      <td>${esc(f.c2)}</td><td>${esc(f.station)}</td><td>${f.age_s.toFixed(1)} s</td>
      ${ctl?.canStop ? `<td><button class="danger sm" data-stopflight="${f.flight_id}" data-label="${esc(f.request_ref || f.uas_id)}">Dừng</button></td>` : ""}</tr>`).join("")}</table>` : `<p class="muted">Không có chuyến đang gửi telemetry.</p>`;
  const locked = Object.entries(live.locked_blocks || {});
  document.getElementById("stn").innerHTML = (locked.length ? `<div class="alert bad" id="locked">Khoá xếp lịch chuyến mới: ${locked.map(([b, s]) =>
      `${esc(b.replace("block-", "khối "))} (mất ${esc(s.join(", "))})`).join("; ")}</div>` : "")
    + live.stations.map((s) => { const [t, c] = LEVEL[s.level] || [s.level, ""]; const w = s.weather || {}; const st = s.status || {};
    const pol = s.policy_applied === false ? ` <span class="badge warn">chưa áp cắt giảm</span>` : "";
    const cut = s.level === "L1" ? ` <small>video ${esc(st.videoMode || "?")}</small>` : s.level === "L4" ? ` <small>camera ${st.cameraOn ? "bật" : "tắt"}, phổ ${st.spectrumOn ? "bật" : "tắt"}${st.upsMinutesLeft != null ? `, lưu điện còn ${Math.round(st.upsMinutesLeft)} phút` : ""}</small>` : "";
    return `<div class="stnrow" data-station="${esc(s.station_id)}"><strong>${esc(s.station_id)}</strong> <span class="badge ${c}">${esc(t)}</span>${pol}${cut}
      <small>${w.windSpeedMs != null ? `gió ${w.windSpeedMs} m/s, giật ${w.windGustMs ?? "—"} m/s (${esc(w.kind)})` : ""}</small></div>`; }).join("");
}

function drawAlerts() {
  // Nhóm cảnh báo theo chuyến; nhóm có báo động nguy cấp lên đầu; cảnh báo không gắn chuyến vào nhóm "Hệ thống".
  const ref = (fid) => { const f = live.flights.find((x) => x.flight_id === fid); return f ? (f.request_ref || f.uas_id) : `chuyến ${String(fid).slice(0, 8)}`; };
  const rank = (a) => (isAlarm(a) ? 2 : 0) + (a.severity === "critical" ? 1 : 0);
  const groups = new Map();
  for (const a of alerts.values()) { const k = a.flight_id || ""; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(a); }
  const list = [...groups.entries()].map(([k, xs]) => [k, xs.sort((a, b) => rank(b) - rank(a) || b.raised_at.localeCompare(a.raised_at))])
    .sort((a, b) => rank(b[1][0]) - rank(a[1][0]) || b[1][0].raised_at.localeCompare(a[1][0].raised_at));
  document.getElementById("alerts").innerHTML = list.length ? list.map(([k, xs]) => `<div class="agroup ${k && k === selId ? "sel" : ""}">
    <div class="aghead">${k ? `<button class="link" data-sel="${k}" title="Tô sáng chuyến này trên bản đồ">${esc(ref(k))}</button>` : "Hệ thống"} <small>${xs.length} cảnh báo</small></div>
    ${xs.map((a) => { const [t, c] = SEV[a.severity];
    return `<div class="alertrow ${c} ${isAlarm(a) ? "blink" : ""}" data-id="${a.id}" data-kind="${a.kind}"${a.flight_id ? ` data-flight="${a.flight_id}"` : ""}><div><span class="badge ${c}">${esc(t)}</span> <strong>${esc(KIND[a.kind] || a.kind)}</strong>
      ${a.state === "acknowledged" ? `<span class="badge">Đã xác nhận</span>` : ""} <small>${hhmmss(a.raised_at)}</small></div>
      <div>${esc(a.message)}</div>
      ${canAck ? `<div class="row">${a.state === "open" ? `<button data-ack="${a.id}">Xác nhận</button>` : ""}<button data-res="${a.id}">Đóng</button></div>` : ""}</div>`; }).join("")}</div>`).join("")
    : `<p class="muted">Không có cảnh báo đang mở.</p>`;
  drawAlarmBar();
}

function onAlertEvent(e) {
  const a = e.alert;
  if (a.resolved_at) alerts.delete(a.id); else alerts.set(a.id, a);
  drawAlerts();
  if (e.kind === "alert.raised" || e.kind === "alert.escalated") {
    const shown = Date.now();
    const rec = { kind: a.kind, severity: a.severity, from_source_ms: a.t_source ? shown - Date.parse(a.t_source) : null,
                  from_receive_ms: a.t_receive ? shown - Date.parse(a.t_receive) : null };
    window.__b1AlertLatency.push(rec);
    if (a.severity !== "info") document.getElementById("lat").textContent =
      `Cảnh báo gần nhất: ${KIND[a.kind] || a.kind}, hiện sau ${rec.from_source_ms ?? "—"} ms tính từ giờ nguồn (${rec.from_receive_ms ?? "—"} ms từ lúc B1 nhận)`;
  }
}

async function stream() {
  const el = document.getElementById("live");
  let after = null;
  for (;;) {
    try {
      const tok = await accessToken();
      const r = await fetch(`/v1/live/stream${after != null ? `?after=${after}` : ""}`, { headers: { Authorization: `Bearer ${tok}` } });
      if (!r.ok) throw new Error(`luồng lỗi ${r.status}`);
      el.classList.add("on");
      el.querySelector("span").textContent = "Đang nhận dữ liệu trực tiếp";
      const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += value;
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
          const ev = /^event: (.*)$/m.exec(chunk)?.[1], data = /^data: (.*)$/m.exec(chunk)?.[1];
          if (!data) continue;
          const d = JSON.parse(data);
          if (ev === "hello") after = d.seq;
          else if (ev === "alert") { after = d.seq; onAlertEvent(d); drawLive(); if (/^COMMAND_|INCIDENT_|BOUNDARY/.test(d.alert.kind)) ctl?.refresh(); }
          else if (ev === "live") { live = d; trails.add(d.flights || []); drawLive(); }
        }
      }
    } catch (e) { el.querySelector("span").textContent = `Mất luồng: ${e.message}. Thử lại…`; }
    el.classList.remove("on");
    await new Promise((res) => setTimeout(res, 2000));
  }
}

async function start() {
  if (!(await init())) {
    main.innerHTML = `<div class="login card"><h1>Bản đồ trực tiếp</h1><p>Dành cho cán bộ bộ phận quản lý hành lang.</p><button class="primary" id="lg">Đăng nhập</button><p><a href="/">Chọn vai trò khác</a></p></div>`;
    document.getElementById("lg").addEventListener("click", login);
    return;
  }
  me = await api("/v1/me");
  shareMe(me);
  canAck = (me.roles.includes("corridor_head") || me.roles.includes("duty_safety_officer")) && me.mfa;
  document.getElementById("who").innerHTML = `<button id="thm" aria-pressed="false">Nền tối</button><span>${esc(me.display_name)}</span><button id="lo">Đăng xuất</button>`;
  applyTheme(localStorage.getItem("b1.ops.theme") === "dark");
  document.getElementById("thm").addEventListener("click", () => {
    const dark = !document.body.classList.contains("dark");
    localStorage.setItem("b1.ops.theme", dark ? "dark" : "light"); applyTheme(dark);
  });
  document.getElementById("lo").addEventListener("click", logout);
  main.innerHTML = `<div class="boardbar muted"><span>Kéo tiêu đề để di chuyển khung, kéo góc dưới phải để đổi kích thước, nút ⧉ để tách khung ra cửa sổ riêng (kéo sang màn hình khác). Bố cục lưu trên máy này.</span>
      <button class="sm" id="lreset">Khôi phục bố cục mặc định</button></div>
    <div class="phoneview" role="tablist" aria-label="Chọn khung">${[["map", "Bản đồ"], ["alerts", "Cảnh báo"], ["flights", "Chuyến"], ["more", "Khác"]]
      .map(([v, t]) => `<button role="tab" data-view="${v}" aria-selected="${v === "map"}">${t}${v === "alerts" ? ' <b id="acount"></b>' : ""}</button>`).join("")}</div>
    <div id="board" data-view="map"></div><div id="alarmbar" class="alarmbar" hidden></div>`;
  const legend = `<details class="legendbox"${matchMedia("(max-width: 760px)").matches ? "" : " open"}><summary>Chú giải</summary><div class="legend"><span><i class="lg-ok"></i>Chuyến tuân thủ</span><span><i class="lg-bad"></i>Không tuân thủ hoặc nguy cấp</span>
      <span><i class="lg-adsb"></i>ADS-B</span><span><i class="lg-rid"></i>Remote ID lạ</span><span><i class="lg-normal"></i>Vùng bình thường ±500 m</span>
      <span><i class="lg-cont"></i>Vùng dự phòng ±750 m</span><span><i class="lg-trail"></i>Vệt 20 giây</span><span><i class="lg-vec"></i>Vector dự báo</span>
      <span><i class="lg-coast"></i>Ngoại suy (mất mẫu quá 2 giây)</span><span><i class="lg-lost"></i>Mất vết (quá 15 giây)</span></div>
      <p class="muted hint">Trỏ chuột vào chuyến để xem nhãn đầy đủ, nhấp để chọn; lăn chuột để phóng to, kéo để dịch, nhấp đúp để về toàn tuyến.
      Ngưỡng vùng là giá trị demo (D6).</p></details>`;
  board = mountBoard(document.getElementById("board"), [
    { id: "map", title: "Bản đồ trực tiếp", x: 0, y: 0, w: 7, h: 20, minW: 3, minH: 8,
      head: `<div class="mapbar"><button class="sm" data-zoom="in" aria-label="Phóng to">+</button><button class="sm" data-zoom="out" aria-label="Thu nhỏ">−</button>
        <button class="sm" data-zoom="all">Toàn tuyến</button><span id="zoomlvl" class="muted">×1,0</span>
        <label class="inline">Vector <select id="vecs">${[30, 60, 120].map((v) => `<option value="${v}">${v} giây</option>`).join("")}</select></label></div>`,
      body: `<div id="mapwrap"></div><div class="mapfoot"><div class="live" id="live"><i class="dot"></i><span>Đang nối luồng…</span></div>
        <p class="muted" id="lat"></p>${legend}</div>` },
    { id: "alerts", title: "Cảnh báo đang mở", x: 7, y: 0, w: 5, h: 9, minW: 3, minH: 4,
      head: `<button id="snd" class="sm" aria-pressed="false">Âm thanh: tắt</button>`, body: `<div id="alerts"></div>` },
    { id: "flights", title: "Chuyến đang bay", x: 7, y: 9, w: 5, h: 6, minW: 3, minH: 3, body: `<div id="flt"></div>` },
    { id: "stations", title: "Trạm RIS", x: 7, y: 15, w: 5, h: 5, minW: 2, minH: 3, body: `<div id="stn"></div>` },
    { id: "control", title: "Thang dừng, lệnh, nhiệm vụ, sự cố", x: 0, y: 20, w: 12, h: 10, minW: 3, minH: 3, body: `<div id="control"></div>` },
  ], { key: "b1.ops.live.layout", onResize: () => { if (P) drawLive(); }, single: ONLY, onPop: ONLY ? null : popOut, onReturn: returnWidget });
  if (ONLY) {
    document.body.classList.add("popout");
    document.title = `B1 – ${document.querySelector(`.widget[data-widget="${ONLY}"] h2`)?.textContent || "Vận hành"}`;
    chan?.postMessage({ type: "popped", id: ONLY });
    addEventListener("pagehide", () => chan?.postMessage({ type: "returned", id: ONLY }));
  } else {
    // Khôi phục trạng thái tách đã lưu, rồi hỏi các cửa sổ còn mở; widget không có cửa sổ trả lời thì hiện lại.
    let saved = []; try { saved = JSON.parse(localStorage.getItem(POPKEY) || "[]"); } catch { /* bỏ qua */ }
    saved.forEach((id) => markPopped(id, true));
    const alive = new Set();
    const hear = ({ data: m }) => { if (m.type === "popped") alive.add(m.id); };
    chan?.addEventListener("message", hear);
    chan?.postMessage({ type: "ping" });
    setTimeout(() => { chan?.removeEventListener("message", hear); saved.forEach((id) => { if (!alive.has(id)) markPopped(id, false); }); }, 800);
  }
  document.getElementById("lreset").addEventListener("click", () => board.reset());
  // Điện thoại: mỗi lần một khung (Bản đồ, Cảnh báo, Chuyến, Khác = trạm và thang dừng); máy tính không dùng nút này.
  document.querySelector(".phoneview").addEventListener("click", (e) => { const b = e.target.closest("[data-view]"); if (b) setPhoneView(b.dataset.view); });
  // Bảng chuyến vẽ lại 5 lần/giây: bắt nút "Dừng" ngay khi nhấn xuống, kẻo nút bị thay giữa lúc nhấn và nhả.
  main.addEventListener("pointerdown", (ev) => {
    if (ev.target.dataset.stopflight) ctl.stopFlight(ev.target.dataset.stopflight, ev.target.dataset.label);
  });
  document.addEventListener("pointerdown", unlockAudio);
  main.addEventListener("click", async (ev) => {
    if (ev.target.dataset.stopflight) { ctl.stopFlight(ev.target.dataset.stopflight, ev.target.dataset.label); return; }
    if (ev.target.dataset.goview) { setPhoneView(ev.target.dataset.goview); return; }
    const zb = ev.target.dataset.zoom;
    if (zb) { if (zb === "all") setView({ x: 0, y: 0, w: P.W }); else zoomAt(zb === "in" ? 0.6 : 1 / 0.6, view.x + view.w / 2, view.y + view.h / 2); return; }
    if (dragged && ev.target.closest("#map")) { dragged = false; return; }
    if (ev.target.id === "snd") {
      soundOn = !soundOn; localStorage.setItem("b1.ops.sound", soundOn ? "on" : "off");
      unlockAudio(); drawSoundBtn(); if (soundOn) beep("other"); return;
    }
    const id = ev.target.dataset.ack || ev.target.dataset.res;
    if (!id) {
      // Chọn chuyến: nhấp vào tên nhóm cảnh báo, một cảnh báo, một chuyến trên bản đồ hoặc một dòng của bảng chuyến.
      if (ev.target.closest("button, a, input, select, textarea, dialog")  && !ev.target.dataset.sel) return;
      const el = ev.target.closest("[data-sel], #alerts [data-flight], #map [data-flight], #flt tr[data-flight]");
      if (el) select(el.dataset.sel || el.dataset.flight);
      return;
    }
    try { const a = await api(`/v1/alerts/${id}/acknowledge`, { method: "POST", body: { resolve: !!ev.target.dataset.res } });
          if (a.resolved_at) alerts.delete(a.id); else alerts.set(a.id, a); drawAlerts(); } catch (e) { toast(e.message); }
  });
  const [st, cl, open, snap] = await Promise.all([api("/v1/airspace/state"), api("/v1/surveillance/centerline"),
                                                  api("/v1/alerts?open=true&limit=500"), api("/v1/live")]);
  const geo = await api("/v1/airspace/blocks");
  blocks = geo.items.map((b) => ({ ...b, status: (st.blocks.find((x) => x.id === b.id) || {}).status }));
  line = cl;
  open.items.forEach((a) => alerts.set(a.id, a));
  live = snap;
  ctl = mountControl({ api, esc, toast, me, hhmmss, flights: () => live.flights, blocks: () => blocks });
  trails.add(live.flights || []);
  drawSoundBtn();
  const vs = document.getElementById("vecs");
  vs.value = localStorage.getItem("b1.ops.vector_s") || String(PREDICT_S);
  vs.addEventListener("change", () => { localStorage.setItem("b1.ops.vector_s", vs.value); drawLive(); });
  const svgHost = document.getElementById("mapwrap");
  svgHost.addEventListener("pointermove", (ev) => {
    const g = ev.target.closest?.("#map [data-flight]"); const id = g ? g.dataset.flight : null;
    if (id !== hoverId) { hoverId = id; drawLive(); }
  });
  svgHost.addEventListener("pointerleave", () => { if (hoverId) { hoverId = null; drawLive(); } });
  base(); drawLive(); drawAlerts();
  stream();
}

start().catch((e) => { main.innerHTML = `<div class="alert bad">${esc(e.message)}</div>`; });
