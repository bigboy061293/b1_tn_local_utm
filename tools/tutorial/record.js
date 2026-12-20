// Quay video hướng dẫn sử dụng B1 bằng Playwright trên một B1 đang chạy và tools/tutorial/world.py (máy chủ kịch bản ở :9100).
// Mỗi video là một trang trình duyệt quay liên tục; phụ đề tiếng Việt hiện ở cuối màn hình và được ghi ra tệp .srt cùng tên.
// Thao tác chưa có giao diện (chạy xếp lịch, cho phép cất cánh) hiện bằng bảng "Thao tác qua API" với yêu cầu và phản hồi thật
// của B1. Xác nhận hồ sơ, ghi CT-1…8 quay trên màn hình Hồ sơ /ops/registry.
//   node tools/tutorial/record.js <base B1> <thư mục ra> [tên video ...]
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [BASE, OUT, ...ONLY] = process.argv.slice(2);
const WORLD = "http://127.0.0.1:9100";
const W = 1440, H = 900;
fs.mkdirSync(OUT, { recursive: true });

const world = async (name, q = {}) => {
  const r = await fetch(`${WORLD}/${name}?${new URLSearchParams(q)}`);
  const d = await r.json();
  if (!r.ok) throw new Error(`${name}: ${d.error}\n${d.trace}`);
  return d;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const tok = (f) => fs.readFileSync(f, "utf8").trim();
const vnDate = (d) => new Date(d.getTime() + 7 * 3600e3).toISOString().slice(0, 10);
const localDT = (d) => new Date(d.getTime() + 7 * 3600e3).toISOString().slice(0, 16);

let browser, TOK, S = {};

// ---------- một video ----------
class Video {
  constructor(name, title) { this.name = name; this.title = title; this.caps = []; this.cap = null; this.role = ""; }

  async open() {
    this.ctx = await browser.newContext({ viewport: { width: W, height: H }, recordVideo: { dir: path.join(OUT, ".raw"), size: { width: W, height: H } },
                                         locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" });
    await this.ctx.route("**/.well-known/openid-configuration", (r) => r.fulfill({ json: {
      authorization_endpoint: "https://idp.invalid/auth", token_endpoint: "https://idp.invalid/token", end_session_endpoint: "https://idp.invalid/logout" } }));
    this.p = await this.ctx.newPage();
    this.t0 = Date.now();
    this.p.on("pageerror", (e) => console.error(`[${this.name}] lỗi trang:`, String(e).slice(0, 200)));
    await this.p.goto(`${BASE}/v1/disclaimers`);
  }

  async close() {
    this.endCap();
    const v = this.p.video();
    await this.ctx.close();
    fs.renameSync(await v.path(), path.join(OUT, `${this.name}.webm`));
    const srt = this.caps.map((c, i) => `${i + 1}\n${ts(c.a)} --> ${ts(c.b)}\n${c.text}\n`).join("\n");
    fs.writeFileSync(path.join(OUT, `${this.name}.srt`), srt);
    fs.writeFileSync(path.join(OUT, `${this.name}.json`), JSON.stringify({ title: this.title, captions: this.caps }, null, 1));
  }

  // Đăng nhập bằng vai trò: đặt phiên vào sessionStorage của cả cổng khách hàng và trang vận hành.
  async as(roleKey, roleLabel) {
    this.role = roleLabel;
    const t = tok(TOK[roleKey]);
    await this.p.evaluate((t) => {
      const s = JSON.stringify({ access: t, exp: Date.now() + 3 * 3600e3 });
      sessionStorage.setItem("b1.portal.session", s); sessionStorage.setItem("b1.ops.session", s);
    }, t);
  }

  async go(url, waitSel) {
    await this.p.goto(`${BASE}${url}`);
    if (waitSel) await this.p.waitForSelector(waitSel, { timeout: 30000 });
    await this.paint();
  }

  // Phụ đề + nhãn vai trò, nằm trên lớp trên cùng (popover) để không bị hộp thoại che.
  async paint() {
    await this.p.evaluate(({ text, role }) => {
      let el = document.getElementById("tut-cap");
      if (!el) {
        const st = document.createElement("style");
        st.textContent = `#tut-cap{position:fixed;inset:auto 0 0 0;margin:0;border:0;padding:0;background:transparent;width:100%;pointer-events:none}
          #tut-cap .bar{margin:0 auto 18px;max-width:1180px;background:rgba(10,22,40,.88);color:#fff;font:600 23px/1.38 "DejaVu Sans",sans-serif;
            padding:12px 22px;border-radius:12px;box-shadow:0 4px 18px rgba(0,0,0,.35);display:flex;gap:14px;align-items:flex-start}
          #tut-cap .role{flex:none;background:#f4b400;color:#111;font-size:15px;padding:3px 10px;border-radius:8px;margin-top:4px;white-space:nowrap}
          #tut-cap .bar.empty{display:none}
          #mapwrap svg{max-height:calc(100vh - 270px)}
          .tut-ring{position:fixed;border:4px solid #ff3b30;border-radius:10px;pointer-events:none;z-index:2147483647;box-shadow:0 0 0 4px rgba(255,59,48,.25);transition:all .25s}
          #tut-card{position:fixed;inset:0;margin:0;border:0;width:100vw;height:100vh;max-width:none;max-height:none;background:#0b1e36;color:#fff;
            display:flex;flex-direction:column;justify-content:center;align-items:center;font-family:"DejaVu Sans",sans-serif;text-align:center}
          #tut-card h1{font-size:46px;margin:0 0 18px} #tut-card p{font-size:24px;opacity:.85;max-width:1000px;margin:6px}
          #tut-card .k{color:#f4b400;font-size:20px;letter-spacing:.1em;text-transform:uppercase;margin-bottom:24px}
          #tut-api{position:fixed;inset:40px 60px 150px 60px;margin:0;border:0;width:auto;height:auto;max-width:none;max-height:none;background:#0f1722;color:#d6e2f0;
            border-radius:14px;padding:22px 26px;font:15px/1.45 "DejaVu Sans Mono",monospace;overflow:hidden;box-shadow:0 10px 40px rgba(0,0,0,.5)}
          #tut-api h2{font:700 22px "DejaVu Sans",sans-serif;color:#fff;margin:0 0 6px} #tut-api .sub{font:15px "DejaVu Sans",sans-serif;color:#9fb3c8;margin-bottom:12px}
          #tut-api .call{border-top:1px solid #253246;padding:8px 0} #tut-api .m{color:#7cc4ff;font-weight:700} #tut-api .r{color:#f4b400}
          #tut-api .s2{color:#38d39f;font-weight:700} #tut-api .s4{color:#ff6b6b;font-weight:700} #tut-api pre{margin:4px 0 0;white-space:pre-wrap;color:#c7d5e5;max-height:260px;overflow:hidden}`;
        document.head.append(st);
        el = document.createElement("div"); el.id = "tut-cap"; el.setAttribute("popover", "manual");
        el.innerHTML = `<div class="bar"><span class="role"></span><span class="t"></span></div>`;
        document.body.append(el);
      }
      el.querySelector(".t").textContent = text || "";
      el.querySelector(".role").textContent = role || "";
      el.querySelector(".role").style.display = role ? "" : "none";
      el.querySelector(".bar").classList.toggle("empty", !text);
      try { el.hidePopover(); } catch (e) {}
      el.showPopover();
    }, { text: this.cap?.text, role: this.role });
  }

  endCap() { if (this.cap) { this.cap.b = (Date.now() - this.t0) / 1000; this.caps.push(this.cap); this.cap = null; } }

  // Hiện một câu phụ đề và giữ ít nhất `hold` ms (mặc định theo độ dài câu).
  async say(text, hold) {
    this.endCap();
    this.cap = { a: (Date.now() - this.t0) / 1000, text };
    await this.paint();
    await sleep(hold ?? Math.max(2800, Math.min(7000, text.length * 55)));
  }

  async ring(sel, ms = 900) {
    const el = typeof sel === "string" ? this.p.locator(sel).first() : sel;
    await el.evaluate((e) => { const r = e.getBoundingClientRect(); if (r.top < 70 || r.bottom > innerHeight - 140) e.scrollIntoView({ block: "center" }); }).catch(() => {});
    await sleep(150);
    const b = await el.boundingBox();
    if (!b) return;
    await this.p.evaluate((b) => {
      let r = document.querySelector(".tut-ring");
      if (!r) { r = document.createElement("div"); r.className = "tut-ring"; document.body.append(r); }
      Object.assign(r.style, { left: `${b.x - 6}px`, top: `${b.y - 6}px`, width: `${b.width + 12}px`, height: `${b.height + 12}px`, display: "block" });
    }, b);
    await sleep(ms);
  }
  async unring() { await this.p.evaluate(() => document.querySelector(".tut-ring")?.remove()); }

  async click(sel, ms = 700) { await this.ring(sel, ms); await this.p.locator(sel).first().click(); await this.unring(); await this.paint(); }
  async type(sel, text, delay = 35) { await this.ring(sel, 300); await this.p.locator(sel).first().fill(""); await this.p.locator(sel).first().pressSequentially(text, { delay }); await this.unring(); }

  async card(kicker, title, lines = [], ms = 5500) {
    await this.p.evaluate(({ kicker, title, lines }) => {
      const d = document.createElement("div"); d.id = "tut-card"; d.setAttribute("popover", "manual");
      d.innerHTML = `<div class="k"></div><h1></h1>${lines.map(() => "<p></p>").join("")}`;
      d.querySelector(".k").textContent = kicker; d.querySelector("h1").textContent = title;
      d.querySelectorAll("p").forEach((p, i) => { p.textContent = lines[i]; });
      document.body.append(d); d.showPopover();
    }, { kicker, title, lines });
    await this.paint();
    await sleep(ms);
    await this.p.evaluate(() => document.getElementById("tut-card")?.remove());
  }

  // Bảng "Thao tác qua API": yêu cầu và phản hồi thật.
  async apiPanel(title, sub, calls, ms = 7000, caption) {
    this.prevRole = this.role;
    this.role = calls[0]?.role || this.role;
    this.endCap();
    this.cap = { a: (Date.now() - this.t0) / 1000, text: caption || title };
    await this.p.evaluate(({ title, sub, calls }) => {
      const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
      const DROP = /(^id$|_id$|_ids$|_at$|^at$|hash|sha|_until$|^key$|labels|^inputs)/;
      const compact = (v, d = 0) => {
        if (Array.isArray(v)) { const a = v.slice(0, d ? 3 : 4).map((x) => compact(x, d + 1)); if (v.length > a.length) a.push(`… (${v.length} mục)`); return a; }
        if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).filter(([k, x]) => !DROP.test(k) && x !== null && !(Array.isArray(x) && !x.length)).map(([k, x]) => [k, compact(x, d + 1)]));
        return v;
      };
      const short = (v, n) => { const s = JSON.stringify(compact(v), null, 1) ?? ""; return s.length > n ? s.slice(0, n) + "\n…" : s; };
      const d = document.createElement("div"); d.id = "tut-api"; d.setAttribute("popover", "manual");
      const n = calls.length, lim = n > 4 ? 220 : n > 2 ? 420 : 1100;
      d.innerHTML = `<h2>${esc(title)}</h2><div class="sub">${esc(sub)}</div>` + calls.map((c) => `<div class="call">
        <span class="m">${esc(c.method)}</span> ${esc(c.path)} <span class="r">· ${esc(c.role)}</span>
        → <span class="${c.status < 300 ? "s2" : "s4"}">${c.status}</span>
        ${c.body ? `<pre>yêu cầu: ${esc(short(c.body, 300))}</pre>` : ""}<pre>phản hồi: ${esc(short(c.response, lim))}</pre></div>`).join("");
      document.body.append(d); d.showPopover();
    }, { title, sub, calls });
    await this.paint();
    await sleep(ms);
  }
  async apiClose() { await this.p.evaluate(() => document.getElementById("tut-api")?.remove()); this.role = this.prevRole || this.role; this.endCap(); await this.paint(); }

  async waitText(text, timeout = 60000) {
    await this.p.waitForFunction((t) => document.body.innerText.includes(t), text, { timeout });
  }
  async toast(text, timeout = 15000) {
    await this.p.waitForFunction((x) => [...document.querySelectorAll("#toast div")].some((d) => d.textContent.includes(x)), text, { timeout });
  }
}

function ts(s) {
  const ms = Math.round(s * 1000), h = Math.floor(ms / 3600e3), m = Math.floor(ms / 60e3) % 60, sec = Math.floor(ms / 1000) % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")},${String(ms % 1000).padStart(3, "0")}`;
}

// ---------- kịch bản ----------
function flightDay() {
  const d = new Date(Date.now() + 7 * 3600e3);
  d.setUTCDate(d.getUTCDate() + 4);  // sau giờ chốt thứ Sáu, ngày sớm nhất còn xếp được là thứ Ba
  while ([0, 6].includes(d.getUTCDay())) d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

const VIDEOS = {
  async "01-dang-ky-va-dat-lich"(v) {
    const K = "Khách hàng";
    await v.as("cust", K);
    await v.go("/portal/", "h1");
    await v.card("Hướng dẫn sử dụng B1 · Video 1/6", "Đăng ký hồ sơ và đặt lịch bay", [
      "Khách hàng khai phương tiện, người điều khiển, nộp giấy tờ và gửi yêu cầu đặt lịch trên Cổng khách hàng.",
      "Bộ phận quản lý hành lang xác nhận hồ sơ; kỳ xếp lịch 16:00 phân khung theo ưu tiên."]);
    await v.say("Khách hàng đăng nhập Cổng khách hàng B1 tại /portal/ bằng tài khoản do bộ phận quản lý hành lang cấp.");
    await v.say("Trang đầu cho biết hạng khách hàng, số yêu cầu đang theo dõi và thông báo chưa đọc. Bốn tuyên bố cố định luôn hiện ở đầu trang.");
    // phương tiện
    await v.say("Bước 1: khai phương tiện bay. Chọn mục “Phương tiện bay”.", 2500);
    await v.click('#nav a[href="#/aircraft"]');
    await v.p.waitForSelector("#f input[name=uas_id]");
    await v.say("Nhập UAS ID theo số sê-ri ANSI/CTA-2063-A, số đăng ký Việt Nam, mẫu, khối lượng cất cánh tối đa và tốc độ lớn nhất.", 1500);
    await v.type("#f input[name=uas_id]", "1581F5FHD23TN0001");
    await v.type("#f input[name=vn_registration_no]", "VN-UAS-0001");
    await v.type("#f input[name=model]", "Đa cánh quạt giao hàng X8");
    await v.type("#f input[name=mtow_kg]", "9.5");
    await v.type("#f input[name=max_speed_ms]", "18");
    await v.say("Ghi mã thiết bị quản lý hoạt động bay và phiên bản phần mềm, cấu hình vô tuyến. Đổi cấu hình sau khi thử CT-1…8 sẽ làm kết quả cũ mất hiệu lực.", 1500);
    await v.type("#f input[name=flight_mgmt_device_id]", "QLHD-TN-0001");
    await v.type("#f input[name=config_ref]", "fw-1.4/radio-A");
    await v.click("#f button.primary");
    await v.toast("Đã thêm phương tiện");
    await v.say("Phương tiện đã vào danh sách. Nút “Tra I-02” đối chiếu số đăng ký với cơ sở dữ liệu của Bộ Công an khi có kết nối.");
    // người điều khiển
    await v.say("Bước 2: khai người điều khiển.", 2000);
    await v.click('#nav a[href="#/pilots"]');
    await v.type("#f input[name=full_name]", "Lê Văn Phi");
    await v.type("#f input[name=unified_id]", "072091000123");
    await v.click("#f button.primary");
    await v.toast("Đã thêm");
    await v.say("Người điều khiển đã được thêm.", 2200);
    // giấy tờ
    await v.say("Bước 3: nộp giấy tờ. Mỗi giấy tờ gắn với khách hàng, phương tiện hoặc người điều khiển, kèm số và thời hạn hiệu lực.");
    await v.click('#nav a[href="#/documents"]');
    await v.p.waitForSelector("#f select[name=kind]");
    const ac = await v.p.$eval("#f select[name=owner]", (s) => [...s.options].map((o) => o.value));
    const own = { customer: ac.find((x) => x.startsWith("customer")), aircraft: ac.find((x) => x.startsWith("aircraft")), pilot: ac.find((x) => x.startsWith("pilot")) };
    const docs = [["registration_certificate", "aircraft", "GCN-DK-2026-0451"], ["technical_status_certificate", "aircraft", "GXN-KT-2026-0112"],
      ["pilot_licence", "pilot", "GP-DK-0907"], ["test_permit", "customer", "GPTN-2026-03"], ["insurance", "customer", "BH-TNDS-88812"]];
    for (const [i, [kind, o, num]] of docs.entries()) {
      await v.p.selectOption("#f select[name=kind]", kind);
      await v.p.selectOption("#f select[name=owner]", own[o]);
      await v.type("#f input[name=number]", num, i ? 10 : 40);
      await v.p.fill("#f input[name=valid_from]", "2026-01-01");
      await v.p.fill("#f input[name=valid_to]", "2027-12-31");
      if (i === 0) await v.ring("#f", 1200);
      await v.click("#f button.primary", i ? 250 : 700);
      await v.toast("Đã nộp");
      await sleep(i ? 500 : 1500);
    }
    await v.say("Năm giấy tờ đã nộp, đang ở trạng thái “Đã nộp, chờ xác nhận”. Chỉ giấy tờ đã được Trưởng bộ phận xác nhận và còn hiệu lực mới được tính.");
    // đặt lịch
    const day = flightDay();
    S.day = day;
    await v.say("Bước 4: đặt lịch bay. Chọn phương tiện, người điều khiển, nhóm ưu tiên, khối và ngày bay.");
    await v.click('#nav a[href="#/new"]');
    await v.p.waitForSelector("#grid table");
    await v.p.fill("#f input[name=from]", day);
    await v.p.dispatchEvent("#f input[name=from]", "change");
    await v.p.waitForSelector(`button.slot[data-k="${day}|0"]`);
    await v.say("Bảng khung bay: mỗi ngày 4 khung 2 giờ; ô “Còn trống” bấm được, ô xám là khối đã kín. Chọn khung 1 và khung 2.", 1500);
    await v.click(`button.slot[data-k="${day}|0"]`);
    await v.p.waitForSelector("#check .alert");
    await v.click(`button.slot[data-k="${day}|1"]`);
    await v.p.waitForSelector("#check .alert");
    await v.ring("#check", 600);
    await v.say("Trước khi gửi, Cổng xem trước điều kiện hồ sơ. Giấy tờ chưa được xác nhận nên Cổng báo còn thiếu, vẫn gửi được và nhận số tạm, giữ chỗ 3 ngày làm việc.", 6500);
    await v.unring();
    await v.click("#submit");
    await v.p.waitForSelector("#result .alert");
    await v.ring("#result", 600);
    await v.say("Yêu cầu được nhận với số tạm TAM-…, kèm hạn bổ sung hồ sơ và danh sách mục còn thiếu.");
    await v.unring();
    await v.click('#nav a[href="#/requests"]');
    await v.p.waitForSelector("tr.link");
    await v.click("tr.link");
    await v.p.waitForSelector("#recheck");
    await v.say("Chi tiết yêu cầu ghi rõ “Lịch sử chặn”: từng quy tắc chưa đạt (đăng ký, tình trạng kỹ thuật, CT-1…8, giấy phép…) và thời điểm kiểm.", 6000);
    // cán bộ xác nhận trên màn hình Hồ sơ
    const reqUrl = new URL(v.p.url());
    await v.say("Trưởng bộ phận không có nút “duyệt yêu cầu bay”: việc của Trưởng bộ phận là làm cho hồ sơ đủ, trên màn hình Hồ sơ /ops/registry.", 3000);
    await v.as("head", "Trưởng bộ phận");
    await v.go("/ops/registry", "#pane table");
    await v.ring("#pane .card:first-child table", 600);
    await v.say("Thẻ “Việc cần làm”: yêu cầu bay đang chờ, cột “Hồ sơ còn thiếu” kiểm theo đúng quy tắc của kỳ xếp lịch 16:00.", 6000);
    await v.unring();
    await v.say("Bảng “Giấy tờ chờ xác nhận”: mở từng giấy tờ, đối chiếu số, hiệu lực, chủ giấy tờ với bản khách gửi rồi bấm “Xác nhận đúng”.", 2500);
    for (let i = 0; i < 5; i++) {
      await v.p.waitForSelector("[data-doc]", { timeout: 15000 });
      await v.click("[data-doc]", i ? 200 : 700);
      await v.p.waitForSelector("#vok");
      await sleep(i ? 500 : 2500);
      if (i === 0) await v.ring("#vf", 1500);
      await v.click("#vok", i ? 200 : 600);
      await v.toast("Đã xác nhận");
      await sleep(800);
    }
    await v.say("Giấy tờ sai thì bấm “Từ chối” và ghi lý do; khách đọc được lý do trên Cổng và nộp lại.", 4000);
    v.p.once("dialog", (d) => d.accept());
    await v.say("Bảng “Thiết bị quản lý hoạt động bay chưa xác nhận”: đối chiếu thiết bị thật rồi bấm “Xác nhận thiết bị”.", 2500);
    await v.click("[data-dev]");
    await v.toast("Đã xác nhận thiết bị");
    await v.p.waitForSelector("#pane ul.miss li", { timeout: 15000 });
    await v.ring("#pane .card:first-child table", 600);
    await v.say("Cột “Hồ sơ còn thiếu” chỉ còn “Kết quả CT”: việc của Kỹ thuật viên bay thử.", 4500);
    await v.unring();
    await v.as("tech", "Kỹ thuật viên bay thử");
    await v.go("/ops/registry#/ct", "#pick");
    const acId = await v.p.$eval("#pick", (s) => [...s.options].find((o) => o.text.includes("Công ty Bay Thử"))?.value);
    await v.p.selectOption("#pick", acId);
    await v.p.waitForSelector("#rf");
    await v.say("Thẻ “Kết quả CT-1…8”: chọn phương tiện, xem từng bài (đạt, hiệu lực 12 tháng, cấu hình lúc thử) và ghi kết quả đo ngoài hiện trường.", 3000);
    await v.ring("#rf", 500);
    await v.type("#rr", "BB-CT-1/2026");
    await v.click("#rf button[type=submit]");
    await v.toast("Đã ghi CT-1");
    await world("ct_rest");
    await v.p.reload(); await v.p.waitForSelector("#rf"); await v.paint();
    await v.ring("#ctbox table", 500);
    await v.say("Kỹ thuật viên ghi lần lượt đủ 8 bài. Đổi phần mềm bay hoặc cấu hình vô tuyến sau đó thì kết quả cũ báo “đã đổi cấu hình” và phải thử lại.", 6000);
    await v.unring();
    await v.as("cust", K);
    await v.go(`/portal/${reqUrl.hash}`, "#recheck");
    await v.say("Quay lại Cổng: khách bấm “Kiểm lại hồ sơ” để đổi số tạm thành số chính thức, giữ nguyên thời điểm đến (nếu khách không bấm, kỳ xếp lịch 16:00 cũng tự kiểm lại).", 2500);
    await v.click("#recheck");
    await v.p.waitForFunction(() => /HL-/.test(document.querySelector("h1")?.textContent || ""), null, { timeout: 15000 });
    await v.paint();
    await v.say("Yêu cầu nhận số chính thức HL-… và vị trí trong hàng chờ.");
    // tranh chấp khung + kỳ xếp lịch
    const cp = await world("competitor", { day });
    const run = await world("schedule_run");
    await v.apiPanel("Xung đột lịch: hai yêu cầu cùng khung 1, Khối 1", "Một khách khác (nhóm ưu tiên 2) đặt cùng khung. Kỳ xếp lịch 16:00 xếp theo: nhóm ưu tiên → quyền đặt lại → hạng khách A, B, C → thời điểm đến.",
      [...cp.calls, ...run.calls], 11000);
    await v.say("Mỗi khối 1 chuyến mỗi khung, toàn hành lang tối đa 2 chuyến mỗi khung. Mọi quyết định và lý do được lưu để giải trình.", 5000);
    await v.apiClose();
    await v.p.reload(); await v.p.waitForSelector("h1 .badge"); await v.paint();
    await v.ring("table", 600);
    await v.say("Kết quả trên Cổng: “Xếp được một phần”. Khung 1 không xếp được vì “Khối đã xếp cho yêu cầu ưu tiên hơn”; khung 2 đã xếp lịch.", 7000);
    await v.unring();
    await v.click('#nav a[href="#/"]');
    await v.p.waitForSelector(".notif");
    await v.say("Thông báo trên Cổng: đã nhận yêu cầu, hồ sơ chưa đủ, kết quả xếp lịch; sau này có nhắc lịch T − 7, T − 3, T − 1. Bấm vào thông báo để đánh dấu đã đọc.", 6500);
    await v.say("Lưu ý: ở lần xác nhận cuối T − 3 ngày làm việc, B1 kiểm lại hồ sơ kèm bảo hiểm; thiếu thì khung bị huỷ và khách được báo.", 6000);
  },

  async "02-vung-troi-va-cho-phep-cat-canh"(v) {
    const HD = "Trưởng bộ phận";
    await world("tokens");
    S.flights = await world("flights");
    await v.as("head", HD);
    await v.go("/ops/", "#map");
    await v.card("Hướng dẫn sử dụng B1 · Video 2/6", "Kích hoạt vùng trời và cho phép cất cánh", [
      "Trưởng bộ phận lập kế hoạch kích hoạt khối, gửi gói dữ liệu hiệp đồng, ghi kết quả và kích hoạt.",
      "Cán bộ an toàn bay trực ban kiểm danh mục 5 mục và ký cho phép cất cánh."]);
    await v.say("Trang vận hành /ops/ “Vùng trời”: bản đồ 4 khối của hành lang, tô màu theo trạng thái, cập nhật trực tiếp theo luồng sự kiện.");
    await v.ring(".legend", 500);
    await v.say("Xanh: đang kích hoạt. Vàng: đã hiệp đồng, chờ kích hoạt. Xám: chưa kích hoạt. Đỏ: rào địa lý cứng. Khối 2–4 đã kích hoạt; Khối 1 thì chưa.", 6500);
    await v.unring();
    await v.say("Trưởng bộ phận lập kế hoạch: “Lập theo lịch đã xếp” gom mọi chuyến trong một ngày; ở đây lập thủ công Khối 1 cho khung giờ bay hôm nay.", 3000);
    const now = new Date();
    await v.p.selectOption("#mf select[name=block_id]", "block-1");
    await v.p.fill("#mf input[name=starts_at]", localDT(new Date(now.getTime() - 5 * 60e3)));
    await v.p.fill("#mf input[name=ends_at]", localDT(new Date(now.getTime() + 5 * 3600e3)));
    await v.ring("#mf", 1200);
    await v.click("#mf button");
    await v.toast("Đã lập kế hoạch");
    await v.p.waitForSelector('#acts button[data-act="coord"]');
    await v.ring("#acts table.acts tr:has(button[data-act=coord])", 500);
    await v.say("Kế hoạch mới ở trạng thái “Đã lập”, chụp lại tầng độ cao 20–150 m so với mặt đất và danh sách chuyến.");
    await v.unring();
    await v.click('#acts tr:has(button[data-act=coord]) button[data-act="pkg"]');
    await v.p.waitForSelector("dialog pre.pkg");
    await v.paint();
    await v.say("“Gói dữ liệu”: mã khối, tầng, khung giờ, toạ độ đỉnh WGS84, thông tin chuyến. Tải được dạng văn bản (đưa vào công văn), GeoJSON và ED-269, cùng một mã băm SHA-256.", 7500);
    await v.p.click("dialog button[data-close]");
    await v.say("Sau khi gửi gói cho cơ quan điều hành bay, ghi kết quả hiệp đồng: số công văn, cơ quan; kết quả gắn với mã băm của đúng gói đã gửi.", 3000);
    await v.click('#acts button[data-act="coord"]');
    await v.p.waitForSelector("dialog #cf");
    await v.paint();
    await v.type("dialog input[name=reference]", "CV 125/QLHL-ĐHB");
    await v.type("dialog input[name=counterpart]", "Cơ quan điều hành bay (giả lập)");
    await v.click("dialog #cf button.primary");
    await v.toast("Đã ghi hiệp đồng");
    await v.p.waitForSelector('#acts button[data-act="activate"]');
    await v.say("Khối 1 chuyển vàng: đã hiệp đồng. Kích hoạt được sớm nhất 60 phút trước giờ bắt đầu.", 3500);
    await v.click('#acts button[data-act="activate"]');
    await v.toast("Đã kích hoạt khối");
    await v.p.waitForSelector('#map path[data-block="block-1"][data-status="active"]');
    await v.say("Khối 1 chuyển xanh ngay trên bản đồ. Rào địa lý theo ranh khối đang kích hoạt tự áp dụng và không tắt được.", 5000);
    // cho phép cất cánh
    await v.as("dso", "Cán bộ an toàn bay trực ban");
    const bad = await world("clear_bad");
    await v.apiPanel("Thao tác qua API · Cho phép cất cánh (F-04)", "Cán bộ an toàn bay trực ban gửi danh mục 5 mục: thời tiết, trạm RIS, mạng, giám sát tuân thủ, phương án khẩn nguy. Một mục chưa đạt:",
      bad.calls, 9000);
    await v.say("Thiếu điều kiện nào B1 trả 409 kèm danh sách: ngoài danh mục, B1 tự kiểm khung giờ, khối đang kích hoạt, Trưởng bộ phận đang trực, người ký đăng nhập lại trong 10 phút.", 6500);
    await v.apiClose();
    const ok = await world("clear_ok");
    await v.apiPanel("Thao tác qua API · Cho phép cất cánh: đủ điều kiện", "Đủ 5 mục và mọi điều kiện tự kiểm: B1 lập bản ghi cho phép và ký điện tử (JWS ES256), kiểm độc lập bằng khoá công khai.",
      ok.calls, 9000);
    await v.apiClose();
    await world("takeoff_a");
    await v.go("/ops/live", "#map");
    await v.p.waitForSelector("#flt table", { timeout: 30000 });
    await v.p.waitForFunction((r) => document.getElementById("flt").innerText.includes(r), S.flights.A_ref, { timeout: 30000 });
    await v.paint();
    await v.say(`Chuyến ${S.flights.A_ref} cất cánh: B1 nhận telemetry, chuyển chuyến sang “đang bay” và hiện trên “Bản đồ trực tiếp”.`, 6000);
    await v.say("Ghi chú về bản demo: chuyến bay ở đây được tạo bằng công cụ bản sao số để bay ngay hôm nay; khi vận hành, chuyến đến từ kỳ xếp lịch.", 5500);
  },

  async "03-theo-doi-chuyen-bay"(v) {
    await world("tokens");
    await v.as("dso", "Cán bộ an toàn bay trực ban");
    await v.go("/ops/live", "#map .ac");
    await v.card("Hướng dẫn sử dụng B1 · Video 3/6", "Theo dõi chuyến bay", [
      "Bản đồ trực tiếp: vị trí 5 lần/giây, vùng bình thường và vùng dự phòng, ADS-B, Remote ID, trạm RIS.",
      "Cảnh báo hiện ngay, cán bộ trực xác nhận và đóng sau khi xử lý."]);
    await v.say("Bản đồ trực tiếp /ops/live, bố trí theo kiểu màn hình kiểm soát không lưu. Dải xanh nhạt: vùng bình thường ±500 m; dải ngoài: vùng dự phòng ±750 m quanh tim tuyến (giá trị demo, D6).", 6500);
    await v.ring("#map .ac", 400);
    await v.p.hover("#map .ac").catch(() => {});
    await v.say("Mỗi chuyến có nhãn 3 dòng: mã chuyến; độ cao, mũi tên leo hoặc hạ, tốc độ; Km trên tuyến. Trỏ chuột vào để xem nhãn đầy đủ. Phía sau là vệt 20 giây, phía trước là vector dự báo.", 7000);
    await v.unring();
    await v.ring('.widget[data-widget="alerts"] header.whead', 400);
    await v.say("Mỗi khung kéo tiêu đề để di chuyển, kéo góc để đổi kích thước, nút ⧉ để tách ra cửa sổ riêng và kéo sang màn hình khác. Bố cục và nền tối lưu trên máy.", 6500);
    await v.unring();
    await v.ring("#flt", 500);
    await v.say("Bảng “Chuyến đang bay”: km trên tuyến, độ lệch ngang, độ cao so với mặt đất, pin, đường truyền điều khiển, trạm phủ và tuổi mẫu.", 6500);
    await v.unring();
    await v.ring("#stn", 500);
    await v.say("Trạm RIS: mức suy giảm của từng trạm (L0 bình thường) và thời tiết đo tại trạm.", 4000);
    await v.unring();
    await world("traffic", { s: 75 });
    await v.say("Tình huống 1: một tàu bay có người lái (ADS-B) bay qua gần chuyến của khách hàng.", 2000);
    await v.waitText("Tàu bay có người lái", 45000);
    await v.paint();
    await v.ring("#alerts .alertrow", 500);
    await v.say("Cảnh báo NGUY CẤP “Tàu bay có người lái” hiện ngay ở đầu danh sách, kèm khoảng cách ngang và đứng. Vết ADS-B là hình thoi trên bản đồ.", 6500);
    await v.unring();
    await v.say("Cán bộ trực liên lạc với người điều khiển theo phương án, rồi bấm “Xác nhận” để ghi nhận đã xử lý cảnh báo.", 2500);
    await v.click('#alerts .alertrow[data-kind="TRAFFIC"] button[data-ack]');
    await v.waitText("Đã xác nhận");
    await v.say("Cảnh báo chuyển “Đã xác nhận”. Khi tàu bay đi xa, B1 tự đóng cảnh báo.", 4000);
    await world("rid_ghost", { s: 45 });
    await v.say("Tình huống 2: trạm RIS thu được Remote ID của một phương tiện không thuộc chuyến nào đang bay.", 2000);
    await v.waitText("Remote ID lạ", 40000);
    await v.paint();
    await v.ring('#alerts .alertrow[data-kind="RID_UNKNOWN"]', 500);
    await v.say("Cảnh báo “Remote ID lạ” với mã UAS ID thu được; chấm Remote ID lạ hiện trên bản đồ. Báo lực lượng chức năng theo quy chế phối hợp.", 6500);
    await v.unring();
    await world("deviate", { off: 680 });
    await v.say("Tình huống 3: một chuyến lệch khỏi tim tuyến.", 2000);
    await v.ring("#flt", 400);
    await v.say("Theo dõi cột “Lệch” trong bảng chuyến đang bay: độ lệch ngang tăng dần khi phương tiện trôi sang phải.", 1000);
    await v.waitText("Lệch tuyến", 90000);
    await v.unring();
    await v.paint();
    await v.ring('#alerts .alertrow[data-kind="LATERAL_DEVIATION"]', 500);
    await v.say("Ra khỏi vùng bình thường ±500 m: cảnh báo “Lệch tuyến”. Vượt vùng dự phòng ±750 m thì thành nguy cấp và chuyến bị đánh dấu không tuân thủ.", 6500);
    await v.unring();
    await v.click('#alerts .alertrow[data-kind="LATERAL_DEVIATION"] button[data-ack]');
    await world("back");
    await v.say("Cán bộ trực xác nhận và yêu cầu người điều khiển đưa phương tiện về tuyến. Khi cần, dùng thang dừng (video 4).", 6000);
    await sleep(15000);
    await v.say("Phương tiện đã về tuyến. Sau khi xử lý xong, bấm “Đóng” để đóng cảnh báo; mọi thao tác ghi vào nhật ký kiểm toán.", 2500);
    const res = await v.p.$$('#alerts .alertrow button[data-res]');
    for (const sel of ['#alerts .alertrow[data-kind="LATERAL_DEVIATION"] button[data-res]', '#alerts .alertrow[data-kind="RID_UNKNOWN"] button[data-res]']) {
      if (await v.p.$(sel)) await v.click(sel, 500);
      await sleep(800);
    }
    void res;
    await v.say("Cơ quan quản lý (Bộ Quốc phòng, Bộ Công an, Sở…) có tài khoản chỉ đọc: thấy cùng bản đồ và cảnh báo, không có nút thao tác.", 3000);
    await v.as("reg", "Cơ quan quản lý (chỉ đọc)");
    await v.go("/ops/live", "#map .ac");
    await sleep(5000);
  },

  async "04-xu-ly-xung-dot-va-bat-thuong"(v) {
    await world("tokens");
    const DSO = "Cán bộ an toàn bay trực ban";
    await v.as("dso", DSO);
    await v.go("/ops/live", "#map .ac");
    await v.card("Hướng dẫn sử dụng B1 · Video 4/6", "Xử lý xung đột và tình huống bất thường", [
      "Rào địa lý tự ra lệnh hạ cánh; thang dừng 3 cấp; gỡ dừng có văn bản; báo cáo sự cố;",
      "chế độ phục vụ nhiệm vụ an ninh – quốc phòng."]);
    const c = await world("flight_c");
    S.C = c.C;
    await v.say("Tình huống 1: chuyến ở Khối 3 bay dọc tuyến về phía Khối 4, sắp ra khỏi khối được phép.", 2500);
    await v.waitText("Sắp chạm ranh", 120000);
    await v.paint();
    await v.ring('#alerts .alertrow[data-kind="GEOFENCE_NEAR"]', 500);
    await v.say("Còn 200 m tới ranh: cảnh báo “Sắp chạm ranh”, để người điều khiển kịp xử lý.", 4500);
    await v.unring();
    await v.waitText("Vượt ranh", 120000);
    await v.paint();
    await v.ring("#control table.cmds", 500);
    await v.say("Vượt ranh khối: cảnh báo nguy cấp, và B1 TỰ gửi lệnh hạ cánh (nguồn “rào địa lý”), ký điện tử, qua kênh của trạm điều khiển. Rào địa lý không tắt được.", 7000);
    await v.say("Bảng “Lệnh tới phương tiện” theo dõi: đã gửi → đã xác nhận → đang thi hành → đã xong. Quá 5 giây chưa xác nhận hoặc 30 giây chưa thi hành thì có cảnh báo để gọi điện cho người điều khiển.", 7500);
    await v.unring();
    // thang dừng cấp 1
    const refB = (await world("state")).B.ref;
    await v.say(`Tình huống 2: cần dừng ngay chuyến ${refB}. Bấm “Dừng” trên dòng chuyến trong bảng chuyến đang bay (thang dừng cấp 1).`, 3000);
    await v.ring(`button[data-label="${refB}"]`, 700);
    await v.p.locator(`button[data-label="${refB}"]`).dispatchEvent("pointerdown");
    await v.p.waitForSelector(".confirm #c-reason");
    await v.unring(); await v.paint();
    await v.p.selectOption("#c-action", "HOLD");
    await v.type("#c-reason", "Có người lạ vào khu vực cất hạ cánh dự phòng");
    await v.ring("#control .confirm", 500);
    await v.say("Bảng xác nhận ngay trên trang: chọn hành động (hạ cánh tại chỗ, quay về điểm cất cánh, dừng tại chỗ), ghi lý do, rồi “Ra lệnh dừng”.", 5500);
    await v.unring();
    await v.click("#c-go");
    await v.toast("Đã ra lệnh dừng");
    await v.p.waitForFunction(() => [...document.querySelectorAll("table.cmds td")].some((td) => /Đã xong|Đang thi hành/.test(td.textContent)), null, { timeout: 20000 });
    await v.paint();
    await v.ring("#control .card", 500);
    await v.say("Lệnh HOLD đã tới phương tiện, được xác nhận và thi hành trong chưa tới 1 giây; phương tiện dừng lơ lửng tại chỗ chờ xử lý.", 6500);
    await v.unring();
    await v.say("Cấp 2 dừng cả một khối: chọn khối rồi “Dừng khối”. Ví dụ dừng Khối 3 vì thời tiết xấu cục bộ.", 2500);
    await v.p.selectOption("#s-block", "block-3");
    await sleep(2500);  // qua ít nhất một lần trang tự vẽ lại: khối đã chọn phải được giữ
    await v.click("#s-blk");
    await v.p.waitForSelector(".confirm #c-reason");
    const scope = await v.p.textContent("#control .confirm strong");
    if (!scope.includes("Khối 3")) throw new Error(`bảng xác nhận ghi sai khối: ${scope}`);
    await v.type("#c-reason", "Dông cục bộ trên Khối 3");
    await v.click("#c-go");
    await v.toast("Đã ra lệnh dừng");
    await v.p.waitForSelector("#control .alertrow.bad button[data-form=lift]", { timeout: 20000 });
    await v.paint();
    await v.ring("#control .alertrow.bad", 500);
    await v.say("Lệnh dừng khối đang hiệu lực: mọi phương tiện trong khối nhận lệnh, chuyến đã cho phép mà chưa bay bị rút cho phép, không cho cất cánh mới. Cấp 3 dừng toàn hành lang, cùng cách làm.", 7500);
    await v.unring();
    await v.say("Gỡ dừng cần văn bản xác nhận của Ban công tác liên ngành. Thiếu văn bản thì trang chặn ngay.", 2500);
    await v.click("#control button[data-form=lift]");
    await v.click("#control button[data-do=lift]");
    await v.toast("Ghi số văn bản");
    await sleep(1500);
    await v.type("#l-ref", "VB 07/BCT-LN");
    await v.type("#l-by", "Ban công tác liên ngành (giả lập)");
    await v.click("#control button[data-do=lift]");
    await v.toast("Đã gỡ lệnh dừng");
    await v.say("Đã gỡ lệnh dừng; số văn bản và người xác nhận ghi vào nhật ký.", 3500);
    // báo cáo sự cố
    await v.p.waitForSelector("#control button[data-form=sign]", { timeout: 30000 });
    await v.ring("#control .card:has(button[data-form=sign])", 500);
    await v.say("Mỗi sự cố (lệnh dừng, vượt ranh…) B1 tự lập báo cáo nháp, đếm ngược hạn nộp. Cán bộ trực viết tường thuật, đánh dấu xác nhận và ký.", 6000);
    await v.unring();
    await v.click("#control button[data-form=sign]");
    await v.type("#s-text", "Phương tiện được lệnh dừng tại chỗ do có người lạ vào khu vực cất hạ cánh dự phòng; đã gỡ dừng sau khi khu vực an toàn. Không có thiệt hại.", 12);
    await v.p.check("#s-ok");
    await v.click("#control button[data-do=sign]");
    await v.toast("Đã ký báo cáo sự cố");
    await v.say("Báo cáo đã ký thì không sửa được.", 3000);
    // nhiệm vụ
    await world("tokens");
    await v.as("head", "Trưởng bộ phận");
    await v.go("/ops/live", "#map .ac");
    await v.say("Tình huống 3: có văn bản yêu cầu phục vụ nhiệm vụ an ninh – quốc phòng ở Khối 2. Chỉ Trưởng bộ phận kích hoạt.", 2500);
    await v.click("#control button[data-form=mission]");
    await v.type("#m-ref", "CV 33/BCHQS-TM");
    await v.type("#m-ag", "Bộ Chỉ huy quân sự tỉnh (giả lập)");
    await v.p.check("input[name=m-b][value=block-2]");
    await v.ring("#control .confirm", 500);
    await v.say("Kích hoạt sẽ huỷ mọi lịch trong vùng và khung giờ, ra lệnh hạ cánh cho mọi phương tiện đang bay trong vùng, chặn xếp lịch mới; khách được báo và có quyền đặt lại.", 7000);
    await v.unring();
    await v.click("#control button[data-do=mission]");
    await v.toast("Đã kích hoạt nhiệm vụ");
    await sleep(4000);
    await v.ring("#control", 500);
    await v.say("Nhiệm vụ đang hiệu lực; phương tiện trong Khối 2 nhận lệnh hạ cánh (nguồn “nhiệm vụ”).", 5000);
    await v.unring();
    await v.click("#control button[data-form=end]");
    await v.type("#l-ref", "VB 09/BCT-LN");
    await v.type("#l-by", "Ban công tác liên ngành (giả lập)");
    await v.click("#control button[data-do=end]");
    await v.toast("Đã kết thúc nhiệm vụ");
    await v.say("Kết thúc nhiệm vụ cũng cần văn bản xác nhận. Xung đột với USS khác (ASTM F3548) được xử lý trước khi bay: xem tài liệu hướng dẫn, mục Xung đột.", 6000);
  },

  async "05-suy-giam-he-thong"(v) {
    await world("tokens");
    await v.as("dso", "Cán bộ an toàn bay trực ban");
    await v.go("/ops/live", "#map .ac");
    await v.card("Hướng dẫn sử dụng B1 · Video 5/6", "Suy giảm hệ thống L1 – L4", [
      "Trạm RIS mất cáp quang, chạy lưu điện hoặc mất hẳn: B1 cắt giảm có thứ tự, không bao giờ cắt dữ liệu an toàn,",
      "cảnh báo chặng suy giảm và khoá xếp lịch khối bị ảnh hưởng."]);
    await v.ring("#stn", 500);
    await v.say("Mức trạm: L0 bình thường; L1 đường truyền 4G/5G; L2 mất trạm; L4 chạy lưu điện. (L3 là máy chủ trung tâm hỏng: trạm tự lưu và có màn hình tối thiểu tại trạm.)", 6500);
    await v.unring();
    await world("degrade", { station: "RIS-3", what: "cellular" });
    await v.say("RIS-3 mất cáp quang, chuyển sang 4G/5G.", 2000);
    await v.waitText("L1 4G/5G", 30000);
    await v.p.waitForFunction(() => /video 1080p/.test(document.getElementById("stn").innerText), null, { timeout: 30000 });
    await v.paint();
    await v.ring('#stn .stnrow[data-station="RIS-3"]', 500);
    await v.say("RIS-3 hiện “L1 4G/5G”: B1 gửi chính sách cắt giảm, trạm hạ video xuống 1080p ≤ 2 Mbit/s và giữ nguyên dữ liệu an toàn (ADS-B, Remote ID, telemetry).", 6500);
    await v.unring();
    await world("degrade", { station: "RIS-1", what: "ups", min: 15 });
    await v.say("RIS-1 mất điện lưới, chạy lưu điện còn khoảng 15 phút.", 2000);
    await v.waitText("L4 lưu điện", 30000);
    await v.paint();
    await v.ring('#stn .stnrow[data-station="RIS-1"]', 500);
    await v.say("L4: trạm tắt camera và giám sát phổ để kéo dài thời gian lưu điện. Thời gian lưu điện ít hơn thời gian bay còn lại của chuyến trong chặng thì có cảnh báo “Chặng suy giảm”.", 7000);
    await v.unring();
    await world("degrade", { station: "RIS-2", what: "down" });
    await v.say("RIS-2 mất hẳn (không gửi trạng thái quá 5 giây).", 2000);
    await v.waitText("Khoá xếp lịch chuyến mới", 40000);
    await v.paint();
    await v.ring("#locked", 500);
    await v.say("L2: các khối giáp RIS-2 bị khoá xếp lịch chuyến mới; chuyến đang bay trong các khối đó có cảnh báo “Chặng suy giảm”. Cân nhắc cho hạ cánh nếu không còn giám sát.", 7000);
    await v.unring();
    await world("degrade", { station: "RIS-2", what: "grid" });
    await world("degrade", { station: "RIS-1", what: "grid" });
    await world("degrade", { station: "RIS-3", what: "fiber" });
    await v.say("Khi trạm hoạt động lại, B1 tự gỡ khoá và đóng cảnh báo; trạm gửi bù dữ liệu đã lưu (giữ nhãn thời gian gốc).", 3000);
    await v.p.waitForFunction(() => !document.getElementById("locked"), null, { timeout: 40000 });
    await v.paint();
    await sleep(5000);
    await v.say("Lỗi của chính hệ thống (máy chủ, CSDL, sao lưu) do Prometheus, Alertmanager và Grafana giám sát, gửi cho bộ phận CNTT; màn hình vận hành chỉ hiện cảnh báo an toàn bay.", 7000);
  },

  async "06-ket-thuc-chuyen-va-bao-cao"(v) {
    await world("tokens");
    await v.as("dso", "Cán bộ an toàn bay trực ban");
    await v.go("/ops/live", "#map .ac");
    await v.card("Hướng dẫn sử dụng B1 · Video 6/6", "Kết thúc chuyến bay, đóng khối và báo cáo", [
      "Hạ cánh → B1 lập gói hồ sơ và báo cáo nháp → Trưởng bộ phận đóng khối, hoàn thiện và ký báo cáo kết quả bay thử;",
      "phát lại chuyến bay từ gói hồ sơ."]);
    const st = await world("state");
    await world("land", { name: "A" });
    await v.say(`Chuyến ${st.A.ref} hoàn thành nhiệm vụ bay: người điều khiển cho phương tiện hạ cánh tại điểm cuối (chế độ LAND).`, 3000);
    await v.p.waitForFunction((r) => !document.getElementById("flt").innerText.includes(r), st.A.ref, { timeout: 180000 });
    await v.paint();
    await v.say("Phương tiện tắt động cơ liên tục 10 giây: B1 chuyển chuyến sang “đã hạ cánh”, chuyến rời bảng đang bay, ý định bay trên DSS kết thúc.", 6000);
    for (let i = 0; i < 60; i++) { const r = await world("records", { name: "A" }); if (r.reports?.items?.length) break; await sleep(2000); }
    await world("tokens");
    await v.as("head", "Trưởng bộ phận");
    await v.go("/ops/", "#map");
    await v.say("Trưởng bộ phận đóng Khối 1 khi đã hạ cánh hết. B1 từ chối đóng khi còn chuyến đã cho phép hoặc đang bay trong khối.", 3000);
    const closeSel = '#acts tr:has(td:text-is("Khối 1")) button[data-act="close"]';
    await v.click(closeSel);
    await v.say("Bấm lần nữa trong 4 giây để xác nhận (không dùng hộp thoại của trình duyệt).", 1200);
    await v.p.locator(closeSel).click();
    await v.toast("Đã đóng khối");
    await v.paint();
    await sleep(2500);
    await v.say("Khối 1 về màu xám, kế hoạch chuyển sang “Đã xong”.", 3000);
    await v.go("/ops/reports", "#list");
    await v.p.waitForSelector("#list button[data-open]", { timeout: 60000 });
    await v.say("Báo cáo kết quả bay thử: B1 lập nháp ngay sau khi có gói hồ sơ, gồm 11 nhóm nội dung tính từ dữ liệu bay, kèm hạn ký.", 3000);
    await v.click("#list button[data-open]");
    await v.p.waitForSelector("#t-obj");
    await v.type("#t-obj", "Bay thử giao hàng tuyến Khối 1, ngoài tầm nhìn, 100 m so với mặt đất.", 20);
    await v.p.evaluate(() => document.querySelectorAll(".rgroup")[2]?.scrollIntoView({ block: "center" }));
    await v.paint();
    await v.say("Các nhóm số liệu (cất, hạ cánh, quãng đường, tuân thủ tuyến, cảnh báo, lệnh, đường truyền…) do B1 tính, người dùng không sửa; chỉ viết mục tiêu, kết luận, ghi chú.", 7000);
    await v.type("#t-con", "Đạt mục tiêu; có một lần dừng tại chỗ theo lệnh, đã gỡ dừng; không có sự cố gây thiệt hại.", 15);
    await v.click("#save");
    await v.toast("Đã lưu nháp");
    await v.p.check("#s-ok");
    await v.ring("#sign", 500);
    await v.say("Trưởng bộ phận đánh dấu đã đọc và “Ký báo cáo”. B1 lưu PDF, chữ ký và mã băm; báo cáo đã ký không sửa được.", 3500);
    await v.p.locator("#sign").click();
    await v.unring();
    await v.toast("Đã ký báo cáo");
    await v.paint();
    await sleep(2000);
    await v.say("Có liên kết tải “PDF đã ký” và “Phát lại đúng gói này”.", 3000);
    await v.go("/ops/replay", "button[data-open]");
    await v.say("Phát lại: chọn chuyến, B1 mở gói hồ sơ (telemetry, Remote ID, ADS-B, cảnh báo, lệnh) đã niêm phong bằng mã băm.", 2500);
    await v.click("button[data-open]");
    await v.p.waitForSelector("#map .ac", { timeout: 60000 });
    await v.paint();
    await v.p.selectOption("#speed", "10");
    await v.click("#play");
    await v.say("Phát 10×, kéo thanh thời gian, nhảy tới từng sự kiện để giải trình sau chuyến bay.", 8000);
    await v.say("Hết phần hướng dẫn. Chi tiết từng bước, phân quyền và câu hỏi thường gặp: xem tài liệu “Hướng dẫn sử dụng B1”.", 5000);
  },
};

(async () => {
  browser = await chromium.launch({ args: ["--lang=vi-VN"] });
  TOK = (await world("tokens")).tokens;
  const names = ONLY.length ? ONLY : Object.keys(VIDEOS);
  const sfile = path.join(OUT, ".state.json");
  if (fs.existsSync(sfile)) S = JSON.parse(fs.readFileSync(sfile, "utf8"));
  let failed = 0;
  for (const name of names) {
    const v = new Video(name, name);
    await v.open();
    const t = Date.now();
    try { await VIDEOS[name](v); console.log(`${name}: xong sau ${Math.round((Date.now() - t) / 1000)} s`); }
    catch (e) { failed++; console.error(`${name}: LỖI`, e); await v.p.screenshot({ path: path.join(OUT, `${name}-loi.png`) }).catch(() => {}); }
    await v.close();
    fs.writeFileSync(sfile, JSON.stringify(S));
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
