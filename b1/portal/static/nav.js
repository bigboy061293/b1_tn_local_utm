// Điện thoại (màn hình hẹp hơn 760 px): thanh tab dưới đáy với 4 việc chính và nút "Thêm".
// "Thêm" mở một tấm chứa các mục còn lại và khối tài khoản (tên, Nền tối, Đăng xuất) chuyển từ đầu trang xuống.
// Máy tính giữ nguyên thanh điều hướng cũ. Dùng chung cho cổng khách hàng (#nav) và các trang vận hành (.opsnav).

import { accessToken } from "./auth.js";
import { opsProfile } from "./roles.js";

const nav = document.querySelector("#nav, .opsnav");
const portal = nav?.id === "nav";
// Bốn việc dùng nhiều nhất của mỗi cổng; các mục khác vào "Thêm".
const MAIN = portal ? ["#/", "#/new", "#/requests", "#/documents"] : ["/ops/live", "/ops/registry", "/ops/", "/ops/area"];
const SHORT = { "Yêu cầu của tôi": "Yêu cầu", "Đặt lịch bay": "Đặt lịch", "Bản đồ trực tiếp": "Bản đồ", "Người điều khiển": "Người lái",
  "Phương tiện bay": "Phương tiện", "Bay khu vực": "Khu vực" };
const phone = matchMedia("(max-width: 760px)");

if (nav) {
  const links = [...nav.querySelectorAll("a")];
  const bar = document.createElement("nav");
  bar.className = "tabbar"; bar.setAttribute("aria-label", "Điều hướng chính");
  const sheet = document.createElement("div");
  sheet.id = "sheet"; sheet.className = "sheet"; sheet.hidden = true;
  sheet.innerHTML = `<div class="sheet-panel" role="dialog" aria-label="Thêm"><div class="sheet-links"></div>
    <div class="sheet-push" hidden><button type="button" id="pushbtn">Bật thông báo trên máy này</button><small class="muted" id="pushnote"></small></div>
    <div class="sheet-who"></div></div>`;
  document.body.append(sheet, bar);
  const more = document.createElement("button");
  more.type = "button"; more.className = "more"; more.textContent = "Thêm";
  more.setAttribute("aria-expanded", "false"); more.setAttribute("aria-controls", "sheet");
  // Dựng thanh tab và tấm "Thêm" theo danh sách trang chính; trang vận hành gọi lại khi biết vai trò.
  const build = (mainHrefs, hide = []) => {
    const shown = links.filter((a) => !hide.includes(a.getAttribute("href")));
    links.forEach((a) => { a.hidden = !shown.includes(a); });
    const main = mainHrefs.map((h) => shown.find((a) => a.getAttribute("href") === h)).filter(Boolean);
    const rest = shown.filter((a) => !main.includes(a));
    nav.prepend(...main);  // máy tính: trang chính của vai trò đứng đầu menu
    bar.innerHTML = main.map((a) => `<a href="${a.getAttribute("href")}">${SHORT[a.textContent.trim()] || a.textContent.trim()}</a>`).join("");
    bar.append(more);
    sheet.querySelector(".sheet-links").innerHTML = rest.map((a) => `<a href="${a.getAttribute("href")}">${a.textContent.trim()}</a>`).join("");
    mark();
  };
  const open = (on) => { sheet.hidden = !on; more.setAttribute("aria-expanded", String(on)); };
  more.addEventListener("click", () => open(sheet.hidden));
  sheet.addEventListener("click", (e) => { if (e.target === sheet || e.target.closest("a, button")) open(false); });
  addEventListener("keydown", (e) => { if (e.key === "Escape") open(false); });

  const here = (href) => portal
    ? (() => { const h = location.hash || "#/"; return h === href || (href === "#/requests" && h.startsWith("#/requests/")); })()
    : href === location.pathname || (href !== "/ops/" && location.pathname.startsWith(href));
  const mark = () => {
    let any = false;
    bar.querySelectorAll("a").forEach((a) => { const on = here(a.getAttribute("href")); a.classList.toggle("on", on); any ||= on;
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    more.classList.toggle("on", !any);
  };
  build(MAIN);
  addEventListener("hashchange", () => { mark(); open(false); });

  // Trang vận hành theo vai trò (roles.js): dùng vai trò đã biết trong phiên để không nhấp nháy, cập nhật khi trang tải xong /v1/me.
  // Lần đầu vào /ops/ trong phiên (ngay sau khi chọn vai trò Người quản lý và đăng nhập) thì chuyển tới trang mở đầu của vai trò.
  if (!portal) {
    const apply = (roles) => {
      const p = opsProfile(roles); if (!p) return;
      build(p.main, p.hide);
      if (!sessionStorage.getItem("b1.ops.landed")) {
        sessionStorage.setItem("b1.ops.landed", "1");
        if (location.pathname === "/ops/" && !location.search.includes("code=") && p.start !== "/ops/") location.replace(p.start);
      }
    };
    const known = JSON.parse(sessionStorage.getItem("b1.ops.me") || "null");
    if (known) apply(known.roles);
    addEventListener("b1:me", (e) => apply(e.detail.roles));
  }

  // Khối tài khoản: trên điện thoại chuyển vào tấm "Thêm", trên máy tính trả về đầu trang. Các trang vẫn tìm nó theo id.
  const who = document.getElementById("who"), home = who?.parentElement, anchor = who?.nextSibling;
  const place = () => {
    if (!who) return;
    if (phone.matches) sheet.querySelector(".sheet-who").append(who);
    else if (who.parentElement !== home) home.insertBefore(who, anchor);
    if (!phone.matches) open(false);
  };
  place(); phone.addEventListener("change", place);
  document.body.classList.add("has-tabbar");
}

// Bảng thành thẻ trên điện thoại: mỗi dòng một thẻ, cột đầu là thông tin chính, các cột sau có nhãn lấy từ tiêu đề cột.
// Áp cho mọi bảng dữ liệu (trừ bảng chọn khung bay), kể cả bảng vẽ lại sau khi tải; CSS chỉ đổi dạng ở màn hình hẹp.
function stackTables(root = document) {
  root.querySelectorAll("table:not(.slots):not(.nostack)").forEach((t) => {
    const head = t.querySelector("tr");
    if (!head || !head.querySelector("th") || head.querySelector("td")) return;
    const labels = [...head.children].map((th) => th.textContent.trim());
    head.classList.add("thead");
    t.classList.add("stack");
    t.querySelectorAll("tr").forEach((tr) => {
      if (tr === head) return;
      [...tr.children].forEach((td, i) => { if (!td.hasAttribute("data-label")) td.setAttribute("data-label", labels[i] || ""); });
    });
  });
}
// Lời hướng dẫn dài (đoạn chữ xám trên 160 ký tự) gập vào nút "?" trên điện thoại; máy tính vẫn hiện đủ.
function foldHelp(root) {
  root.querySelectorAll("p.muted:not(.helptext)").forEach((el) => {
    if (el.textContent.trim().length < 160 || el.closest("table, .sheet")) return;
    el.classList.add("helptext");
    const b = document.createElement("button");
    b.type = "button"; b.className = "helpbtn"; b.textContent = "? Hướng dẫn"; b.setAttribute("aria-expanded", "false");
    b.addEventListener("click", () => { const on = el.classList.toggle("open"); b.setAttribute("aria-expanded", String(on)); });
    el.before(b);
  });
}
const mainEl = document.querySelector("main");
if (mainEl) {
  let queued = false;
  new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; stackTables(mainEl); foldHelp(mainEl); }); } })
    .observe(mainEl, { childList: true, subtree: true });
  stackTables(mainEl); foldHelp(mainEl);
}


// ---------- cài như ứng dụng và thông báo đẩy ----------
// Service worker đặt dưới /portal/ hoặc /ops/ (mỗi cổng là một ứng dụng). Nút trong tấm "Thêm" bật thông báo đẩy:
// khách hàng nhận thông báo của Cổng, cán bộ có quyền xác nhận cảnh báo nhận báo động nguy cấp.
const APP = location.pathname.startsWith("/ops") ? "ops" : "portal";
const b64 = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
async function authed(path, body) {
  const tok = await accessToken();
  if (!tok) throw new Error("cần đăng nhập");
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => null);
  if (!r.ok) throw new Error(d?.detail || `lỗi ${r.status}`);
  return d;
}
async function setupPush() {
  if (!("serviceWorker" in navigator) || location.search.includes("w=")) return;
  const reg = await navigator.serviceWorker.register(`/${APP}/sw.js`, { scope: `/${APP}/` }).catch(() => null);
  const box = document.querySelector(".sheet-push"), btn = document.getElementById("pushbtn"), note = document.getElementById("pushnote");
  if (!reg || !box || !("PushManager" in window) || !("Notification" in window)) {
    if (box && /iPhone|iPad/.test(navigator.userAgent)) { box.hidden = false; btn.hidden = true;
      note.textContent = "Muốn nhận thông báo trên iPhone: bấm Chia sẻ › Thêm vào Màn hình chính, rồi mở B1 từ biểu tượng đó."; }
    return;
  }
  const cfg = await fetch("/v1/push/config").then((r) => r.json()).catch(() => null);
  if (!cfg?.enabled) return;
  box.hidden = false;
  let noAlerts = false;
  const show = async () => {
    const sub = await reg.pushManager.getSubscription();
    btn.textContent = sub ? "Tắt thông báo trên máy này" : "Bật thông báo trên máy này";
    btn.dataset.on = sub ? "1" : "";
    note.textContent = Notification.permission === "denied" ? "Trình duyệt đang chặn thông báo của B1: mở cài đặt trang web để cho phép."
      : sub && noAlerts ? "Tài khoản này không xác nhận cảnh báo nên máy này không nhận báo động."
      : sub ? (APP === "ops" ? "Máy này nhận báo động nguy cấp khi B1 không mở." : "Máy này nhận thông báo khi yêu cầu được xếp lịch, duyệt hoặc cần bổ sung.")
      : "";
  };
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      const sub = await reg.pushManager.getSubscription();
      if (sub) { await authed("/v1/push/subscriptions/remove", { endpoint: sub.endpoint }).catch(() => null); await sub.unsubscribe(); }
      else {
        if ((await Notification.requestPermission()) !== "granted") return;
        const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64(cfg.public_key) });
        const j = s.toJSON();
        const r = await authed("/v1/push/subscriptions", { endpoint: j.endpoint, keys: j.keys, scope: APP })
          .catch(async (e) => { await s.unsubscribe(); throw e; });
        if (APP === "ops" && !r.alerts) noAlerts = true;
      }
    } catch (e) {
      note.textContent = /403|quyền|không có/.test(e.message) && APP === "ops"
        ? "Chỉ cán bộ xác nhận cảnh báo (Trưởng bộ phận, Cán bộ trực ban) nhận báo động trên điện thoại." : `Không bật được thông báo: ${e.message}`;
      return;
    }
    finally { btn.disabled = false; }
    show();
  });
  show();
}
setupPush();
