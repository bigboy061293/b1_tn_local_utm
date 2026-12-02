// AT-09 trên màn hình: chụp bản đồ trực tiếp /ops/live khi có trạm suy giảm, hoặc màn hình tối thiểu tại trạm khi trung tâm hỏng.
// node tools/at_step7_ui.js ops <base> <tệp token> <ảnh> <chuỗi chờ>   |   node tools/at_step7_ui.js edge <url trạm> <ảnh>
const { chromium } = require("playwright");
const fs = require("fs");
(async () => {
  const [mode, ...a] = process.argv.slice(2);
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const p = await ctx.newPage();
  const errs = [];
  p.on("pageerror", (e) => errs.push(String(e)));
  let text = "";
  try {
    if (mode === "ops") {
      const [base, tokFile, shot, want] = a;
      const tok = fs.readFileSync(tokFile, "utf8").trim();
      await ctx.addInitScript((t) => sessionStorage.setItem("b1.ops.session", JSON.stringify({ access: t, exp: Date.now() + 3 * 3600e3 })), tok);
      await ctx.route("**/.well-known/openid-configuration", (r) => r.fulfill({ json: {
        authorization_endpoint: "https://idp.invalid/auth", token_endpoint: "https://idp.invalid/token", end_session_endpoint: "https://idp.invalid/logout" } }));
      await p.goto(`${base}/ops/live`);
      await p.waitForFunction((w) => document.body.innerText.includes(w), want, { timeout: 30000 });
      await p.waitForTimeout(1500);
      text = await p.evaluate(() => document.body.innerText);
      await p.screenshot({ path: shot, fullPage: true });
    } else {
      const [url, shot] = a;
      await p.goto(url);
      await p.waitForSelector("#central", { timeout: 15000 });
      await p.waitForTimeout(1200);
      text = await p.evaluate(() => document.body.innerText);
      await p.screenshot({ path: shot, fullPage: true });
    }
  } catch (e) { errs.push(String(e).slice(0, 300)); }
  await b.close();
  console.log(JSON.stringify({ ok: errs.length === 0, page_errors: errs, text: text.slice(0, 4000) }));
})();
