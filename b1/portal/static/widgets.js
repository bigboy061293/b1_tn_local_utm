// Bảng widget cho màn hình vận hành: mỗi khung là một widget trên lưới 12 cột, kéo tiêu đề để di chuyển,
// kéo góc dưới phải (hoặc phím mũi tên trên góc đó) để đổi kích thước. Bố cục lưu trên máy theo từng trang.
// Khi hai widget chồng nhau, widget bị đè được đẩy xuống; sau đó mọi widget dồn lên trên cho kín chỗ trống.

export const COLS = 12;
export const ROW_PX = 32;
const GAP = 14;

const overlap = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

// Đẩy các widget đè lên `moved` xuống dưới nó, rồi dồn tất cả lên trên. Trả bố cục mới, không sửa đầu vào.
export function settle(items, movedId) {
  const L = items.map((i) => ({ ...i }));
  const moved = L.find((i) => i.id === movedId);
  if (moved) {
    let changed = true;
    for (let guard = 0; changed && guard < 200; guard++) {
      changed = false;
      for (const a of L) for (const b of L) {
        if (a === b || b === moved || !overlap(a, b)) continue;
        if (a === moved || a.y <= b.y) { b.y = a.y + a.h; changed = true; }
      }
    }
  }
  // Dồn lên: widget đang kéo giữ chỗ trước, các widget khác xét từ trên xuống, tránh chỗ đã chiếm rồi dồn lên hết mức.
  const order = [...L].sort((a, b) => (a === moved ? -1 : b === moved ? 1 : (a.y - b.y) || (a.x - b.x)));
  const done = [];
  for (const it of order) {
    if (it !== moved) {
      while (done.some((d) => overlap(it, d))) it.y++;
      while (it.y > 0 && !done.some((d) => overlap({ ...it, y: it.y - 1 }, d))) it.y--;
    }
    done.push(it);
  }
  return L;
}

export function clampItem(it, def) {
  const w = Math.min(Math.max(it.w, def.minW || 2), COLS), h = Math.max(it.h, def.minH || 3);
  return { ...it, w, h, x: Math.min(Math.max(it.x, 0), COLS - w), y: Math.max(it.y, 0) };
}

// single: chỉ hiện một widget, phủ kín cửa sổ (cửa sổ tách riêng). onPop(id) / onReturn(id): nút tách ra, đưa về.
export function mountBoard(host, defs, { key, onResize, single = null, onPop, onReturn } = {}) {
  const byId = Object.fromEntries(defs.map((d) => [d.id, d]));
  const fallback = () => defs.map(({ id, x, y, w, h }) => ({ id, x, y, w, h }));
  let layout;
  try {
    const saved = JSON.parse(localStorage.getItem(key) || "null");
    layout = Array.isArray(saved) && defs.every((d) => saved.some((s) => s.id === d.id))
      ? saved.filter((s) => byId[s.id]).map((s) => clampItem(s, byId[s.id])) : fallback();
  } catch { layout = fallback(); }
  layout = settle(layout);

  host.classList.add("board");
  host.style.setProperty("--cols", COLS); host.style.setProperty("--row", `${ROW_PX}px`); host.style.setProperty("--gap", `${GAP}px`);
  host.innerHTML = defs.map((d) => `<section class="widget" data-widget="${d.id}" aria-label="${d.title}">
    <header class="whead"><span class="wgrip" title="Kéo để di chuyển" aria-hidden="true">⠿</span><h2>${d.title}</h2>${d.head || ""}
      ${onPop ? `<button class="sm wpop" data-pop="${d.id}" title="Tách ra cửa sổ trình duyệt riêng, kéo sang màn hình khác" aria-label="Tách ${d.title} ra cửa sổ riêng">⧉</button>` : ""}</header>
    <div class="wbody">${d.body}</div>
    <div class="wgone" hidden><p>Khung này đang mở ở cửa sổ riêng.</p><div class="row"><button class="sm" data-refocus="${d.id}">Mở lại cửa sổ</button>
      <button class="sm" data-return="${d.id}">Đưa về đây</button></div></div>
    <div class="wresize" tabindex="0" role="button" aria-label="Đổi kích thước ${d.title}: phím mũi tên đổi rộng, cao; Shift và mũi tên để di chuyển"
      title="Kéo để đổi kích thước"></div></section>`).join("");

  const el = (id) => host.querySelector(`.widget[data-widget="${id}"]`);
  if (single) { host.classList.add("single"); el(single)?.classList.add("only"); }
  host.addEventListener("click", (e) => {
    const t = e.target.closest("[data-pop], [data-return], [data-refocus]"); if (!t) return;
    if (t.dataset.pop || t.dataset.refocus) onPop?.(t.dataset.pop || t.dataset.refocus); else onReturn?.(t.dataset.return);
  });
  function apply() {
    for (const it of layout) {
      const s = el(it.id).style;
      s.gridColumn = `${it.x + 1} / span ${it.w}`; s.gridRow = `${it.y + 1} / span ${it.h}`;
    }
    onResize?.();
  }
  function save() { localStorage.setItem(key, JSON.stringify(layout)); }
  function update(id, patch) {
    const it = layout.find((i) => i.id === id);
    const next = clampItem({ ...it, ...patch }, byId[id]);
    if (next.x === it.x && next.y === it.y && next.w === it.w && next.h === it.h) return;
    layout = settle(layout.map((i) => i.id === id ? next : i), id);
    apply();
  }
  const cell = () => { const r = host.getBoundingClientRect(); return { cw: (r.width - GAP * (COLS - 1)) / COLS + GAP, rh: ROW_PX + GAP }; };

  let drag = null;
  host.addEventListener("pointerdown", (e) => {
    if (single || matchMedia("(max-width: 900px)").matches) return;
    const w = e.target.closest(".widget"); if (!w) return;
    const mode = e.target.closest(".wresize") ? "size" : e.target.closest(".wgrip, .whead h2") ? "move" : null;
    if (!mode) return;
    e.preventDefault();
    const it = layout.find((i) => i.id === w.dataset.widget);
    drag = { id: it.id, mode, sx: e.clientX, sy: e.clientY, it: { ...it }, c: cell() };
    w.classList.add("dragging");
    host.setPointerCapture?.(e.pointerId);
  });
  host.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = Math.round((e.clientX - drag.sx) / drag.c.cw), dy = Math.round((e.clientY - drag.sy) / drag.c.rh);
    update(drag.id, drag.mode === "size" ? { w: drag.it.w + dx, h: drag.it.h + dy } : { x: drag.it.x + dx, y: drag.it.y + dy });
  });
  const end = () => { if (!drag) return; el(drag.id).classList.remove("dragging"); drag = null; save(); };
  host.addEventListener("pointerup", end); host.addEventListener("pointercancel", end);
  host.addEventListener("keydown", (e) => {
    const h = e.target.closest(".wresize"); if (!h) return;
    const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!d) return;
    e.preventDefault();
    const id = h.closest(".widget").dataset.widget, it = layout.find((i) => i.id === id);
    update(id, e.shiftKey ? { x: it.x + d[0], y: it.y + d[1] } : { w: it.w + d[0], h: it.h + d[1] });
    save(); h.focus();
  });
  apply();
  return {
    // Đánh dấu widget đang mở ở cửa sổ khác: ẩn nội dung, hiện chỗ giữ chỗ với nút đưa về.
    setPopped(id, on) {
      const w = el(id); if (!w) return;
      w.classList.toggle("popped", on); w.querySelector(".wgone").hidden = !on;
      onResize?.();
    },
    reset() { localStorage.removeItem(key); layout = settle(fallback()); apply(); },
    layout: () => layout.map((i) => ({ ...i })),
  };
}
