// Thử màn hình báo cáo kết quả bay thử /ops/reports (bước 6) bằng Playwright: Trưởng bộ phận mở nháp, viết mục tiêu, kết luận,
// ghi chú, ký; tải PDF. Chụp ảnh docs/img/ops-report.png, ops-report-signed.png.
// node tools/at_step6_report_ui.js <base> <tệp token Trưởng bộ phận> <thư mục ảnh> <mã báo cáo>
const { chromium } = require("playwright");
const fs = require("fs");
(async () => {
  const [base, tokFile, outDir, reportId] = process.argv.slice(2);
  const tok = fs.readFileSync(tokFile, "utf8").trim();
  const b = await chromium.launch();
  const steps = [], errs = [];
  const ctx = await b.newContext({ viewport: { width: 1280, height: 1000 }, deviceScaleFactor: 2, acceptDownloads: true });
  await ctx.addInitScript((t) => sessionStorage.setItem("b1.ops.session", JSON.stringify({ access: t, exp: Date.now() + 3 * 3600e3 })), tok);
  await ctx.route("**/.well-known/openid-configuration", (r) => r.fulfill({ json: {
    authorization_endpoint: "https://idp.invalid/auth", token_endpoint: "https://idp.invalid/token", end_session_endpoint: "https://idp.invalid/logout" } }));
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errs.push(String(e)));
  p.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
  const toastHas = (s) => p.waitForFunction((x) => [...document.querySelectorAll("#toast div")].some((d) => d.textContent.includes(x)), s, { timeout: 10000 });
  async function step(name, fn) {
    const t0 = Date.now();
    try { await fn(); steps.push({ step: name, ok: true, ms: Date.now() - t0 }); }
    catch (e) { steps.push({ step: name, ok: false, error: String(e).slice(0, 300) }); }
  }
  let pdfBytes = null;
  await step("mở bản nháp từ danh sách", async () => {
    await p.goto(`${base}/ops/reports`);
    await p.click(`button[data-open="${reportId}"]`);
    await p.waitForSelector("#t-obj");
  });
  await step("ký khi chưa đánh dấu đã đọc bị chặn", async () => {
    await p.click("#sign");
    await toastHas("Đánh dấu đã đọc");
  });
  await step("viết mục tiêu, kết luận, ghi chú; lưu nháp", async () => {
    await p.fill("#t-obj", "Bay thử 30 phút qua lại khối 1 (Km 2–12), 100 m so với mặt đất, 12 m/s; đánh giá bám tuyến và đường truyền.");
    await p.fill("#t-con", "Phương tiện bám tuyến trong vùng bình thường; đường truyền suy giảm 2 phút ở phút thứ 10, mất 1 lần khi kết thúc; dừng theo lệnh cán bộ trực.");
    await p.fill('[data-note="c2"]', "Suy giảm do bản sao số tạo, không phải đo thật.");
    await p.click("#save");
    await toastHas("Đã lưu nháp");
    await p.screenshot({ path: `${outDir}/ops-report.png` });
  });
  await step("ký báo cáo", async () => {
    await p.check("#s-ok");
    await p.click("#sign");
    await toastHas("Đã ký báo cáo");
    await p.waitForSelector("#pdf");
    await p.evaluate(() => window.scrollTo(0, 0));
    await p.screenshot({ path: `${outDir}/ops-report-signed.png` });
  });
  await step("tải PDF đã ký", async () => {
    const [d] = await Promise.all([p.waitForEvent("download"), p.click("#pdf")]);
    pdfBytes = fs.readFileSync(await d.path()).length;
  });
  await b.close();
  console.log(JSON.stringify({ steps, pdf_bytes: pdfBytes, page_errors: errs }));
})();
