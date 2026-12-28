// Điện thoại (màn hình hẹp hơn 760 px): thanh tab dưới đáy với 4 việc chính và nút "Thêm".
// "Thêm" mở một tấm chứa các mục còn lại và khối tài khoản (tên, Nền tối, Đăng xuất) chuyển từ đầu trang xuống.
// Máy tính giữ nguyên thanh điều hướng cũ. Dùng chung cho cổng khách hàng (#nav) và các trang vận hành (.opsnav).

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
  sheet.innerHTML = `<div class="sheet-panel" role="dialog" aria-label="Thêm"><div class="sheet-links"></div><div class="sheet-who"></div></div>`;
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
