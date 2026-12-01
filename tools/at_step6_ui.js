// Thử màn hình phát lại /ops/replay (bước 6) bằng Playwright: mở gói, đo thời gian tới khung đầu, phát 10×, kéo thanh thời gian,
// nhảy tới sự kiện, đổi tốc độ 0,1×. Chụp ảnh docs/img/ops-replay.png.
// node tools/at_step6_ui.js <base> <tệp token> <thư mục ảnh> <mã gói>
const { chromium } = require("playwright");
const fs = require("fs");
(async () => {
  const [base, tokFile, outDir, recordId] = process.argv.slice(2);
  const tok = fs.readFileSync(tokFile, "utf8").trim();
  const b = await chromium.launch();
  const steps = [], errs = [];
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
  await ctx.addInitScript((t) => sessionStorage.setItem("b1.ops.session", JSON.stringify({ access: t, exp: Date.now() + 3 * 3600e3 })), tok);
  await ctx.route("**/.well-known/openid-configuration", (r) => r.fulfill({ json: {
    authorization_endpoint: "https://idp.invalid/auth", token_endpoint: "https://idp.invalid/token", end_session_endpoint: "https://idp.invalid/logout" } }));
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errs.push(String(e)));
  p.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
  async function step(name, fn) {
    const t0 = Date.now();
    try { await fn(); steps.push({ step: name, ok: true, ms: Date.now() - t0 }); }
    catch (e) { steps.push({ step: name, ok: false, error: String(e).slice(0, 300) }); }
  }
  let open_ms = null, n = null;
  await step("mở gói từ danh sách chuyến", async () => {
    await p.goto(`${base}/ops/replay`);
    await p.waitForSelector(`button[data-open="${recordId}"]`, { timeout: 20000 });
    const t = Date.now();
    await p.click(`button[data-open="${recordId}"]`);
    await p.waitForSelector("#map .ac", { timeout: 60000 });
    open_ms = Date.now() - t;
    n = await p.evaluate(() => window.__b1Replay.n);
  });
  await step("phát 10× trong 3 giây, khung tiến khoảng 300", async () => {
    await p.selectOption("#speed", "10");
    await p.click("#play");
    await p.waitForTimeout(3000);
    await p.click("#play");
    const i = await p.evaluate(() => window.__b1Replay.index);
    if (i < 200 || i > 400) throw new Error(`chỉ số khung ${i}`);
  });
  await step("kéo thanh thời gian tới phút 11 (đường truyền suy giảm)", async () => {
    await p.$eval("#pos", (el) => { el.value = 6600; el.dispatchEvent(new Event("input")); });
    const txt = await p.textContent("#read");
    if (!/suy giảm/.test(txt)) throw new Error(txt.slice(0, 200));
  });
  await step("thấy khoảng mất dữ liệu ở phút 20", async () => {
    await p.$eval("#pos", (el) => { el.value = 12100; el.dispatchEvent(new Event("input")); });
    const txt = await p.textContent("#read");
    if (!txt.includes("khoảng trống")) throw new Error(txt.slice(0, 200));
  });
  await step("tốc độ 0,1× tiến khoảng 10 khung trong 1 giây", async () => {
    await p.selectOption("#speed", "0.1");
    const a = await p.evaluate(() => window.__b1Replay.index);
    await p.click("#play"); await p.waitForTimeout(1000); await p.click("#play");
    const d = (await p.evaluate(() => window.__b1Replay.index)) - a;
    if (d < 0 || d > 20) throw new Error(`tiến ${d} khung`);
  });
  await step("chụp ảnh", async () => {
    await p.$eval("#pos", (el) => { el.value = 6600; el.dispatchEvent(new Event("input")); });
    await p.evaluate(() => window.scrollTo(0, 0));
    await p.waitForTimeout(300);
    await p.screenshot({ path: `${outDir}/ops-replay.png`, fullPage: false });
  });
  await b.close();
  console.log(JSON.stringify({ open_ms, frames: n, steps, page_errors: errs }));
})();
