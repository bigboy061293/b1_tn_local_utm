// Điện thoại (màn hình hẹp hơn 760 px): thanh tab dưới đáy với 4 việc chính và nút "Thêm".
// "Thêm" mở một tấm chứa các mục còn lại và khối tài khoản (tên, Nền tối, Đăng xuất) chuyển từ đầu trang xuống.
// Máy tính giữ nguyên thanh điều hướng cũ. Dùng chung cho cổng khách hàng (#nav) và các trang vận hành (.opsnav).

const nav = document.querySelector("#nav, .opsnav");
const portal = nav?.id === "nav";
// Bốn việc dùng nhiều nhất của mỗi cổng; các mục khác vào "Thêm".
const MAIN = portal ? ["#/", "#/new", "#/requests", "#/documents"] : ["/ops/live", "/ops/registry", "/ops/", "/ops/area"];
const SHORT = { "Yêu cầu của tôi": "Yêu cầu", "Đặt lịch bay": "Đặt lịch", "Bản đồ trực tiếp": "Bản đồ", "Người điều khiển": "Người lái",
  "Phương tiện bay": "Phương tiện", "Bay khu vực": "Khu vực" };
const phone = matchMedia("(max-width: 760px)");

if (nav) {
  const links = [...nav.querySelectorAll("a")];
  const main = MAIN.map((h) => links.find((a) => a.getAttribute("href") === h)).filter(Boolean);
  const rest = links.filter((a) => !main.includes(a));
  const bar = document.createElement("nav");
  bar.className = "tabbar"; bar.setAttribute("aria-label", "Điều hướng chính");
  bar.innerHTML = main.map((a) => `<a href="${a.getAttribute("href")}">${SHORT[a.textContent.trim()] || a.textContent.trim()}</a>`).join("")
    + `<button type="button" class="more" aria-expanded="false" aria-controls="sheet">Thêm</button>`;
  const sheet = document.createElement("div");
  sheet.id = "sheet"; sheet.className = "sheet"; sheet.hidden = true;
  sheet.innerHTML = `<div class="sheet-panel" role="dialog" aria-label="Thêm"><div class="sheet-links">
    ${rest.map((a) => `<a href="${a.getAttribute("href")}">${a.textContent.trim()}</a>`).join("")}</div><div class="sheet-who"></div></div>`;
  document.body.append(sheet, bar);
  const more = bar.querySelector(".more");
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
  mark(); addEventListener("hashchange", () => { mark(); open(false); });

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
