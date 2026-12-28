// Chụp màn hình bản đồ trực tiếp /ops/live với dữ liệu giả lập, không cần máy chủ B1, PostgreSQL hay bản sao số.
// Kiểm tra nhãn mục tiêu, vệt lịch sử, vector dự báo, ba trạng thái vết, báo động nhấp nháy, chọn chuyến, nền tối.
// node tools/live_ui_mock.js <thư mục ảnh>
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const stat = path.join(root, "b1/portal/static");
const geo = (f) => JSON.parse(fs.readFileSync(path.join(root, "config/corridor", f), "utf8"));
const blocksGj = geo("blocks.geojson"), lineGj = geo("centerline.geojson");
const line = lineGj.features ? lineGj.features[0] : lineGj;
const [a, b] = line.geometry.coordinates;
const lerp = (t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
const brg = (Math.atan2((b[0] - a[0]) * Math.cos(a[1] * Math.PI / 180), b[1] - a[1]) * 180 / Math.PI + 360) % 360;

const now = Date.now();
const iso = (ms) => new Date(ms).toISOString();
function flights(k) { // k = số giây kể từ đầu luồng giả lập
  const f = (id, ref, t, extra) => { const [lon, lat] = lerp(t); return { flight_id: id, request_ref: ref, uas_id: `VN-UAS-${ref.slice(3)}`,
    state: "airborne", lon, lat, alt_agl: 85, alt_amsl: 95, ground_speed: 12, track: brg, vertical_speed: 0, battery_pct: 64, c2: "ok",
    flags: [], armed: true, mode: "AUTO", t_source: iso(now - 12000 + k * 1000), t_receive: iso(now - 12000 + k * 1000), lateral_m: 40, km: 3 + t * 13,
    station: "RIS-1", station_dist_m: 2100, conformance: "conforming", block_ids: [], age_s: 0.2, ...extra }; };
  return [
    f("f-1", "KV-0142", 0.18 + k * 0.0009, { vertical_speed: 1.2, alt_agl: 152, conformance: "nonconforming" }),
    f("f-2", "KV-0139", 0.45 + k * 0.0009, { battery_pct: 22, vertical_speed: -0.8, track: brg + 25 }),
    f("f-3", "KV-0145", 0.66, { age_s: 6.4, t_source: iso(now - 6400) }),
    f("f-4", "KV-0137", 0.82, { age_s: 21, t_source: iso(now - 21000), c2: "lost" }),
  ];
}
const live = (k) => ({ flights: flights(k), adsb: [{ key: "888123", callsign: "VNA123", lon: lerp(0.3)[0] + 0.03, lat: lerp(0.3)[1], alt: 900,
  status: "ok", uncertainty_m: 0, stations: ["RIS-1", "RIS-2"], age_s: 1 }], rid: [], stations: [] });
const alerts = [
  { id: "a1", flight_id: "f-1", kind: "CEILING", severity: "critical", state: "open", message: "Độ cao 152 m vượt trần 150 m", raised_at: iso(now - 4000) },
  { id: "a2", flight_id: "f-2", kind: "LOW_BATTERY", severity: "warning", state: "open", message: "Pin còn 22%", raised_at: iso(now - 30000) },
  { id: "a3", flight_id: "f-4", kind: "TELEMETRY_STALE", severity: "critical", state: "acknowledged", message: "Không nhận telemetry 21 giây", raised_at: iso(now - 19000) },
  { id: "a4", flight_id: null, kind: "BACKUP", severity: "info", state: "open", message: "Sao lưu hằng ngày xong", raised_at: iso(now - 600000) },
];
const sse = () => `event: hello\ndata: {"seq": 1}\n\n` + Array.from({ length: 12 }, (_, k) => `event: live\ndata: ${JSON.stringify(live(k))}\n\n`).join("");
const api = {
  "/v1/me": { display_name: "Trực ban an toàn", roles: ["duty_safety_officer"], mfa: true },
  "/v1/airspace/state": { blocks: blocksGj.features.map((f, i) => ({ id: `block-${i + 1}`, status: i === 0 ? "active" : "inactive" })) },
  "/v1/airspace/blocks": { items: blocksGj.features.map((f, i) => ({ id: `block-${i + 1}`, name: f.properties.name, geometry: f.geometry })) },
  "/v1/surveillance/centerline": { type: "Feature", geometry: line.geometry, properties: { normal_half_width_m: 500, contingency_half_width_m: 750 } },
  "/v1/alerts": { items: alerts },
  "/v1/live": live(0),
  "/v1/stops": { items: [] }, "/v1/commands": { items: [] }, "/v1/missions": { items: [] }, "/v1/incidents": { items: [] },
};

(async () => {
  const out = process.argv[2] || "/tmp";
  const br = await chromium.launch();
  const ctx = await br.newContext({ viewport: { width: 1440, height: 1500 }, deviceScaleFactor: 1 });
  await ctx.addInitScript(() => sessionStorage.setItem("b1.ops.session", JSON.stringify({ access: "x", exp: Date.now() + 3600e3 })));
  await ctx.route("**/*", route);
  async function route(r) {
    const u = new URL(r.request().url());
    if (u.pathname === "/ops/live") return r.fulfill({ path: path.join(stat, "live.html") });
    if (u.pathname.startsWith("/portal/static/")) return r.fulfill({ path: path.join(stat, u.pathname.slice("/portal/static/".length)) });
    if (u.pathname === "/portal/config.json") return r.fulfill({ json: { issuer: "https://idp.invalid", client_id: "x" } });
    if (u.pathname.endsWith("/.well-known/openid-configuration")) return r.fulfill({ json: { authorization_endpoint: "https://idp.invalid/a", token_endpoint: "https://idp.invalid/t" } });
    if (u.pathname === "/v1/live/stream") return r.fulfill({ status: 200, headers: { "Content-Type": "text/event-stream" }, body: sse() });
    const ack = /^\/v1\/alerts\/([^/]+)\/acknowledge$/.exec(u.pathname);
    if (ack) { const a = alerts.find((x) => x.id === ack[1]); return r.fulfill({ json: { ...a, state: "acknowledged" } }); }
    if (u.pathname in api) return r.fulfill({ json: api[u.pathname] });
    if (u.pathname.startsWith("/v1/")) return r.fulfill({ json: { items: [] } });
    return r.fulfill({ status: 404, body: "" });
  }
  const p = await ctx.newPage();
  const errs = [];
  p.on("pageerror", (e) => errs.push(String(e)));
  await p.goto("http://b1.test/ops/live");
  await p.waitForSelector("#map .ac");
  await p.waitForTimeout(800);
  const res = await p.evaluate(() => ({
    states: [...document.querySelectorAll("#map .ac")].map((g) => [g.dataset.flight, g.dataset.track, g.classList.contains("blink")]),
    trail: document.querySelectorAll("#map .ac[data-flight='f-1'] .trail circle").length,
    vec: document.querySelectorAll("#map .ac .vec").length,
    label: [...document.querySelectorAll("#map .ac[data-flight='f-1'] .lbl text")].map((t) => t.textContent),
    blinkRows: document.querySelectorAll("#alerts .alertrow.blink").length,
    groups: [...document.querySelectorAll("#alerts .aghead")].map((x) => x.textContent.replace(/\s+/g, " ").trim()),
  }));
  await p.screenshot({ path: `${out}/live-light.png` });
  const bb = await (await p.$("#map .ac[data-flight='f-2'] .sym")).boundingBox();
  await p.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2);
  await p.waitForTimeout(300);
  res.hoverLines = await p.$$eval("#map .ac[data-flight='f-2'] .lbl text", (xs) => xs.length);
  await p.click("#alerts .alertrow[data-kind='CEILING'] div");
  await p.waitForTimeout(300);
  res.selected = await p.$$eval("#map .ac.sel", (xs) => xs.map((x) => x.dataset.flight));
  res.selRow = await p.$$eval("#flt tr.sel", (xs) => xs.length);
  // Phóng to quanh chuyến KV-0139 để thấy vệt và vector dự báo.
  const b2 = await (await p.$("#map .ac[data-flight='f-2'] .sym")).boundingBox();
  await p.mouse.move(b2.x + b2.width / 2, b2.y + b2.height / 2);
  for (let i = 0; i < 10; i++) { await p.mouse.wheel(0, -100); await p.waitForTimeout(60); }
  await p.waitForTimeout(400);
  res.zoom = await p.textContent("#zoomlvl");
  await p.screenshot({ path: `${out}/live-zoom.png` });
  await p.click("#thm");
  await p.waitForTimeout(400);
  await p.screenshot({ path: `${out}/live-dark.png` });
  res.dark = await p.evaluate(() => document.body.classList.contains("dark") && localStorage.getItem("b1.ops.theme"));
  await p.click("#alerts .alertrow[data-kind='CEILING'] button[data-ack]");
  await p.waitForTimeout(300);
  res.blinkAfterAck = await p.$$eval("#alerts .alertrow.blink", (xs) => xs.length);
  // Đổi kích thước widget cảnh báo bằng cách kéo góc, kiểm tra bố cục được lưu và giữ sau khi tải lại.
  const before = await p.$eval(".widget[data-widget='alerts']", (w) => [w.offsetWidth, w.offsetHeight]);
  const hb = await (await p.$(".widget[data-widget='alerts'] .wresize")).boundingBox();
  await p.mouse.move(hb.x + 9, hb.y + 9); await p.mouse.down();
  await p.mouse.move(hb.x + 9, hb.y + 9 + 230, { steps: 8 }); await p.mouse.up();
  await p.waitForTimeout(300);
  const after = await p.$eval(".widget[data-widget='alerts']", (w) => [w.offsetWidth, w.offsetHeight]);
  // Kéo tiêu đề bản đồ sang phải: bản đồ và cột bên phải đổi chỗ, không widget nào chồng nhau.
  const tb = await (await p.$(".widget[data-widget='map'] .whead h2")).boundingBox();
  await p.mouse.move(tb.x + 10, tb.y + 8); await p.mouse.down();
  await p.mouse.move(tb.x + 10 + 600, tb.y + 8, { steps: 10 }); await p.mouse.up();
  await p.waitForTimeout(300);
  await p.screenshot({ path: `${out}/live-widgets.png` });
  await p.reload(); await p.waitForSelector("#map .ac"); await p.waitForTimeout(500);
  const reloaded = await p.$eval(".widget[data-widget='alerts']", (w) => [w.offsetWidth, w.offsetHeight]);
  const lay = await p.evaluate(() => JSON.parse(localStorage.getItem("b1.ops.live.layout")));
  const ov = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
  res.widgets = { before, after, reloaded, layout: lay, overlaps: lay.some((a, i) => lay.some((b, j) => i < j && ov(a, b))) };
  await p.click("#lreset"); await p.waitForTimeout(300);
  res.widgets.reset = await p.evaluate(() => localStorage.getItem("b1.ops.live.layout"));
  // Tách widget cảnh báo ra cửa sổ riêng; chọn chuyến ở cửa sổ đó thì bản đồ ở cửa sổ chính tô sáng; đóng cửa sổ thì khung hiện lại.
  if (await p.evaluate(() => document.body.classList.contains("dark"))) await p.click("#thm");
  await p.evaluate(() => { localStorage.removeItem("b1.ops.live.layout"); });
  await p.reload(); await p.waitForSelector("#map .ac"); await p.waitForTimeout(400);
  const [pop] = await Promise.all([ctx.waitForEvent("page"), p.click(".widget[data-widget='alerts'] .wpop")]);
  pop.on("pageerror", (e) => errs.push("popout: " + String(e)));
  await pop.waitForSelector("#alerts .alertrow"); await pop.setViewportSize({ width: 640, height: 720 }); await pop.waitForTimeout(500);
  res.popout = { url: pop.url(), visible: await pop.$$eval(".widget", (ws) => ws.filter((w) => getComputedStyle(w).display !== "none").map((w) => w.dataset.widget)),
                 mainPopped: await p.$$eval(".widget.popped", (ws) => ws.map((w) => w.dataset.widget)) };
  await pop.click("#alerts .alertrow[data-kind='LOW_BATTERY'] div");
  await p.waitForTimeout(400);
  res.popout.mainSelected = await p.$$eval("#map .ac.sel", (xs) => xs.map((x) => x.dataset.flight));
  await pop.screenshot({ path: `${out}/live-popout-alerts.png` });
  await p.screenshot({ path: `${out}/live-main-with-popout.png` });
  await p.click(".widget[data-widget='alerts'] [data-return]");
  await p.waitForTimeout(500);
  res.popout.closedAfterReturn = pop.isClosed();
  res.popout.mainPoppedAfter = await p.$$eval(".widget.popped", (ws) => ws.length);
  // Điện thoại: thanh tab dưới đáy, mỗi lần một khung, báo động ghim ở đáy, xác nhận ngay từ thanh báo động.
  const { devices } = require("playwright");
  const mctx = await br.newContext({ ...devices["iPhone 13"] });
  await mctx.addInitScript(() => sessionStorage.setItem("b1.ops.session", JSON.stringify({ access: "x", exp: Date.now() + 3600e3 })));
  await mctx.route("**/*", route);
  const m = await mctx.newPage();
  m.on("pageerror", (e) => errs.push("mobile: " + String(e)));
  await m.goto("http://b1.test/ops/live"); await m.waitForSelector("#map .ac"); await m.waitForTimeout(600);
  const vis = () => m.$$eval("#board .widget", (ws) => ws.filter((w) => getComputedStyle(w).display !== "none").map((w) => w.dataset.widget));
  res.mobile = { tabbar: await m.$$eval(".tabbar a, .tabbar button", (xs) => xs.map((x) => x.textContent.trim())), views: { map: await vis() },
    alarmbar: await m.$eval("#alarmbar", (b) => !b.hidden && b.textContent.replace(/\s+/g, " ").trim()), sw: await m.evaluate(() => document.documentElement.scrollWidth) };
  await m.screenshot({ path: `${out}/mobile-live-map.png` });
  await m.click(".phoneview [data-view=alerts]"); await m.waitForTimeout(200);
  res.mobile.views.alerts = await vis(); res.mobile.alarmbarOnAlerts = await m.$eval("#alarmbar", (b) => !b.hidden);
  await m.screenshot({ path: `${out}/mobile-live-alerts.png` });
  await m.click(".phoneview [data-view=more]"); await m.waitForTimeout(200); res.mobile.views.more = await vis();
  await m.click("#alarmbar button[data-ack]"); await m.waitForTimeout(400);
  res.mobile.alarmbarAfterAck = await m.$eval("#alarmbar", (b) => !b.hidden);
  await m.click(".tabbar .more"); await m.waitForTimeout(200);
  res.mobile.sheet = await m.$$eval(".sheet:not([hidden]) a, .sheet:not([hidden]) .who button", (xs) => xs.map((x) => x.textContent.trim()));
  await m.screenshot({ path: `${out}/mobile-live-more.png` });
  await mctx.close();
  res.page_errors = errs;
  console.log(JSON.stringify(res, null, 1));
  await br.close();
})();
