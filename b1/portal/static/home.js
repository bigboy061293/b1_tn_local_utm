// Trang chủ: chọn vai trò trước khi đăng nhập. Mật khẩu chỉ nhập ở trang của bên cấp danh tính, B1 không nhận mật khẩu.
const ul = document.createElement("ul");
const d = await (await fetch("/v1/disclaimers")).json();
ul.append(...d.items.map((x) => Object.assign(document.createElement("li"), { textContent: x })));
document.getElementById("disclaimers").append(ul);
