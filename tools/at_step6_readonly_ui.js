// AT-12 trên màn hình: tài khoản cơ quan quản lý mở các màn hình vận hành, xem được dữ liệu, không thấy nút thao tác.
// node tools/at_step6_readonly_ui.js <base> <tệp token> <thư mục ảnh> <mã gói> <mã báo cáo>
const { chromium } = require("playwright");
const fs = require("fs");
const ACTIONS = "[data-stopflight], [data-ack], [data-res], [data-act=coord], [data-act=activate], [data-act=cancel], [data-act=close], "
  + "#pf, #mf, #save, #sign, #s-ok, textarea";
(async () => {
  const [base, tokFile, outDir, recordId, reportId] = process.argv.slice(2);
  const tok = fs.readFileSync(tokFile, "utf8").trim();
  const b = await chromium.launch();
  const steps = [], errs = [];
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
  await ctx.addInitScript((t) => sessionStorage.setItem("b1.ops.session", JSON.stringify({ access: t, exp: Date.now() + 3 * 3600e3 })), tok);
  await ctx.route("**/.well-known/openid-configuration", (r) => r.fulfill({ json: {
    authorization_endpoint: "https://idp.invalid/auth", token_endpoint: "https://idp.invalid/token", end_session_endpoint: "https://idp.invalid/logout" } }));
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errs.push(String(e)));
  p.on("console", (m) => { if (m.type() === "error" && !/403/.test(m.text())) errs.push(m.text()); });
  async function step(name, fn) {
    try { await fn(); steps.push({ step: name, ok: true }); }
    catch (e) { steps.push({ step: name, ok: false, error: String(e).slice(0, 300) }); }
  }
  async function noActions() {
    const n = await p.$$eval(ACTIONS, (els) => els.map((e) => e.id || e.tagName + (e.dataset.act ? ":" + e.dataset.act : "")));
    if (n.length) throw new Error("thấy nút thao tác: " + n.join(", "));
  }
  await step("vùng trời: thấy khối và kế hoạch kích hoạt, không có nút lập, hiệp đồng, kích hoạt, đóng", async () => {
    await p.goto(`${base}/ops/`);
    await p.waitForSelector("#acts table", { timeout: 20000 });
    await noActions();
  });
  await step("bản đồ trực tiếp: thấy cảnh báo, chuyến; không có nút dừng, xác nhận, đóng cảnh báo", async () => {
    await p.goto(`${base}/ops/live`);
    await p.waitForSelector("#flt", { timeout: 20000 });
    await p.waitForTimeout(2500);
    await noActions();
    await p.evaluate(() => window.scrollTo(0, 0));
    await p.screenshot({ path: `${outDir}/ops-live-regulator.png` });
  });
  await step("phát lại: mở được gói", async () => {
    await p.goto(`${base}/ops/replay?record=${recordId}`);
    await p.waitForSelector("#map .ac", { timeout: 60000 });
    await noActions();
  });
  await step("báo cáo đã ký: xem được 11 nhóm, không sửa, không ký", async () => {
    await p.goto(`${base}/ops/reports?report=${reportId}`);
    await p.waitForSelector("section.rgroup", { timeout: 20000 });
    const n = await p.$$eval("section.rgroup", (x) => x.length);
    if (n !== 11) throw new Error(`${n} nhóm`);
    await noActions();
  });
  await b.close();
  console.log(JSON.stringify({ steps, page_errors: errs }));
})();
