// Thử màn hình vận hành /ops/live (bước 5) bằng Playwright trên bản sao số: dừng một chuyến, dừng khối, gỡ dừng,
// ký báo cáo sự cố (Cán bộ an toàn bay trực ban); kích hoạt và kết thúc nhiệm vụ (Trưởng bộ phận). Chụp ảnh từng bước.
// node tools/at_step5_ui.js <base> <tệp token cán bộ trực> <tệp token Trưởng bộ phận> <thư mục ảnh> <tên chuyến A> <tên chuyến B>
const { chromium } = require("playwright");
const fs = require("fs");
(async () => {
  const [base, dsoFile, headFile, outDir, refA] = process.argv.slice(2);
  const b = await chromium.launch();
  const steps = [], errs = [];
  async function page(tokFile) {
    const tok = fs.readFileSync(tokFile, "utf8").trim();
    const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
    await ctx.addInitScript((t) => sessionStorage.setItem("b1.ops.session", JSON.stringify({ access: t, exp: Date.now() + 3 * 3600e3 })), tok);
    await ctx.route("**/.well-known/openid-configuration", (r) => r.fulfill({ json: {
      authorization_endpoint: "https://idp.invalid/auth", token_endpoint: "https://idp.invalid/token", end_session_endpoint: "https://idp.invalid/logout" } }));
    const p = await ctx.newPage();
    p.on("pageerror", (e) => errs.push(String(e)));
    p.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
    await p.goto(`${base}/ops/live`);
    await p.waitForSelector("#map .ac", { timeout: 20000 });
    return p;
  }
  const toastHas = (p, s) => p.waitForFunction((x) => [...document.querySelectorAll("#toast div")].some((d) => d.textContent.includes(x)), s, { timeout: 10000 });
  const shot = async (p, name, sel) => { const el = sel ? await p.$(sel) : null; await (el || p).screenshot({ path: `${outDir}/${name}.png` }); };
  async function step(name, fn) {
    const t0 = Date.now();
    try { await fn(); steps.push({ step: name, ok: true, ms: Date.now() - t0 }); }
    catch (e) { steps.push({ step: name, ok: false, error: String(e).slice(0, 300) }); }
  }

  const p = await page(dsoFile);
  await step("dừng một chuyến (cấp 1, HOLD) từ bảng chuyến", async () => {
    await p.locator(`button[data-label="${refA}"]`).dispatchEvent("pointerdown");
    await p.waitForSelector(".confirm #c-reason");
    await p.selectOption("#c-action", "HOLD");
    await p.fill("#c-reason", "Thử màn hình: giữ phương tiện A tại chỗ");
    await shot(p, "ops-stop-confirm", "#control");
    await p.click("#c-go");
    await toastHas(p, "Đã ra lệnh dừng");
    await p.waitForFunction(() => [...document.querySelectorAll("table.cmds td")].some((td) => /Đã xong|Đang thi hành/.test(td.textContent)), null, { timeout: 15000 });
  });
  await step("dừng khối 2 (cấp 2, LAND)", async () => {
    await p.selectOption("#s-block", "block-2");
    await p.click("#s-blk");
    await p.fill("#c-reason", "Thử màn hình: dừng khối 2");
    await p.click("#c-go");
    await toastHas(p, "Đã ra lệnh dừng");
    await p.waitForSelector("#control .alertrow.bad button[data-form=lift]");
    await p.waitForTimeout(2500);
    await shot(p, "ops-stop-active");
  });
  await step("gỡ dừng thiếu văn bản bị chặn ngay trên trang", async () => {
    await p.click("#control button[data-form=lift]");
    await p.click("#control button[data-do=lift]");
    await toastHas(p, "Ghi số văn bản");
  });
  await step("gỡ dừng có văn bản xác nhận", async () => {
    await p.fill("#l-ref", "BCT-UI-01");
    await p.fill("#l-by", "Ban công tác liên ngành (giả lập)");
    await p.click("#control button[data-do=lift]");
    await toastHas(p, "Đã gỡ lệnh dừng");
  });
  await step("ký báo cáo sự cố", async () => {
    await p.waitForSelector("#control button[data-form=sign]");
    await p.click("#control button[data-form=sign]");
    await p.fill("#s-text", "Thử màn hình: phương tiện A được lệnh giữ tại chỗ, đã dừng; không có thiệt hại.");
    await p.check("#s-ok");
    await shot(p, "ops-incident-sign", "#control");
    await p.click("#control button[data-do=sign]");
    await toastHas(p, "Đã ký báo cáo");
  });

  const h = await page(headFile);
  await step("Trưởng bộ phận kích hoạt nhiệm vụ khối 1", async () => {
    await h.click("#control button[data-form=mission]");
    await h.fill("#m-ref", "CV-UI/01/BCHQS");
    await h.fill("#m-ag", "Bộ Chỉ huy quân sự tỉnh (giả lập)");
    await h.check("input[name=m-b][value=block-1]");
    await h.click("#control button[data-do=mission]");
    await toastHas(h, "Đã kích hoạt nhiệm vụ");
    await h.waitForFunction(() => document.querySelectorAll("#control button[data-form=end]").length > 0, null, { timeout: 10000 });
    await h.waitForTimeout(3000);
    await shot(h, "ops-mission");
  });
  await step("kết thúc nhiệm vụ có văn bản xác nhận", async () => {
    await h.click("#control button[data-form=end]");
    await h.fill("#l-ref", "BCT-UI-02");
    await h.fill("#l-by", "Ban công tác liên ngành (giả lập)");
    await h.click("#control button[data-do=end]");
    await toastHas(h, "Đã kết thúc nhiệm vụ");
  });
  console.log(JSON.stringify({ steps, page_errors: errs }));
  await b.close();
})();
