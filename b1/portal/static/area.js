// Cổng khách hàng – Bay khu vực ngoài hành lang: vẽ vùng trên bản đồ vệ tinh, khai sàn, trần, khung giờ; kiểm, nộp, điều chỉnh.
import { L, fmtLatLng, ringLatLngs, satMap } from "./satmap.js";

const TZ = "+07:00";
const tomorrow = () => { const d = new Date(Date.now() + 7 * 3600e3 + 86400e3); return d.toISOString().slice(0, 10); };

export async function areaPage(main, { api, esc, toast, badge, fmtTime, lists }) {
  const [{ usable: aircraft, pilots }, reqs, docs] = await Promise.all([lists(), api("/v1/scheduling/requests"), api("/v1/registry/documents")]);
  const mine = reqs.items.filter((r) => r.kind === "area");
  const permits = docs.items.filter((d) => ["flight_permit", "test_permit"].includes(d.kind) && d.status === "verified" && d.scope);
  if (!aircraft.length || !pilots.length) {
    main.innerHTML = `<h1>Bay khu vực ngoài hành lang</h1><div class="card"><p>Cần khai trước khi đặt lịch:</p><ul>
      ${aircraft.length ? "" : `<li>Phương tiện bay: <a href="#/aircraft">khai phương tiện</a></li>`}
      ${pilots.length ? "" : `<li>Người điều khiển: <a href="#/pilots">khai người điều khiển</a></li>`}</ul></div>`;
    return;
  }
  main.style.maxWidth = "1400px";
  main.innerHTML = `<h1>Bay khu vực ngoài hành lang</h1>
    <p class="muted">Vẽ vùng bay trên bản đồ vệ tinh, khai sàn, trần và giờ bay. Vùng, trần và giờ phải nằm trong phạm vi giấy phép bay
      (viền xanh lá). Yêu cầu được xét ở kỳ xếp lịch 16:00 như bay hành lang.</p>
    <div class="area-layout">
      <div><div id="map" class="satmap"></div>
        <div class="inline" style="margin-top:8px">
          <button type="button" class="primary" id="hereCircle">Vùng tròn quanh vị trí của tôi</button>
          <label><input type="radio" name="mode" value="poly" checked> Đa giác: bấm từng đỉnh</label>
          <label><input type="radio" name="mode" value="circle"> Tròn: bấm tâm</label>
          <button type="button" id="undo">Bỏ đỉnh cuối</button><button type="button" id="clear">Xoá vùng</button>
        </div>
        <div id="shape" class="muted mono" style="margin-top:6px"></div>
      </div>
      <form class="card" id="f">
        <input type="hidden" name="edit_id">
        <div><label>Tên vùng</label><input name="name" required maxlength="80" placeholder="Ví dụ: cánh đồng ấp Bến Mương"></div>
        <div class="grid2" style="margin-top:8px">
          <div><label>Phương tiện bay</label><select name="aircraft_id">${aircraft.map((a) => `<option value="${a.id}">${esc(a.model || "")} · ${esc(a.uas_id)}</option>`).join("")}</select></div>
          <div><label>Người điều khiển</label><select name="pilot_id">${pilots.map((p) => `<option value="${p.id}">${esc(p.full_name)}</option>`).join("")}</select></div>
          <div><label>Sàn (m so với mặt đất)</label><input name="floor_m" type="number" min="0" value="0" required></div>
          <div><label>Trần (m so với mặt đất)</label><input name="ceiling_m" type="number" min="1" value="120" required></div>
          <div id="radiusBox" hidden><label>Bán kính (m)</label><input name="radius_m" type="number" min="50" value="500"></div>
          <div><label>Nhóm ưu tiên</label><select name="priority_group">${[1, 2, 3, 4].map((g) => `<option ${g === 3 ? "selected" : ""}>${g}</option>`).join("")}</select></div>
          <div id="basisBox" hidden><label>Căn cứ khai nhóm 1 hoặc 2 *</label><input name="priority_basis" minlength="5" maxlength="300">
            <small class="muted">Nhóm bạn khai được tính ngay. Trưởng bộ phận đối chiếu căn cứ và có thể đổi nhóm nếu không đúng.</small></div>
        </div>
        <div class="inline" style="margin-top:8px"><label><input type="checkbox" name="bvlos" checked> Bay ngoài tầm nhìn</label></div>
        <h2>Khung giờ bay (giờ Việt Nam)</h2>
        <div id="wins"></div><button type="button" id="addWin">Thêm khung</button>
        <div id="result" style="margin-top:10px"></div>
        <div class="inline" style="margin-top:10px"><button type="button" id="check">Kiểm tra</button>
          <button class="primary" id="submit">Nộp yêu cầu</button><button type="button" id="cancelEdit" hidden>Thôi điều chỉnh</button></div>
      </form>
    </div>
    <h2>Yêu cầu bay khu vực của tôi</h2>
    ${mine.length ? `<table><thead><tr><th>Số</th><th>Vùng</th><th>Khung giờ</th><th>Trạng thái</th><th></th></tr></thead><tbody>
      ${mine.map((r) => `<tr><td class="mono"><a href="#/requests/${r.id}">${esc(r.queue_no)}</a></td><td class="mono">${esc(r.block_ids[0])}</td>
        <td>${fmtTime(r.created_at)}</td><td>${badge(r.status)}</td>
        <td>${["provisional", "queued", "not_scheduled"].includes(r.status) ? `<button type="button" data-edit="${r.id}">Điều chỉnh</button>` : ""}</td></tr>`).join("")}
      </tbody></table>` : `<p class="muted">Chưa có yêu cầu.</p>`}`;

  const f = main.querySelector("#f");
  const { map } = await satMap(main.querySelector("#map"), { center: [11.35, 106.3], zoom: 10 });
  const scopes = permits.map((d) => L.polygon(ringLatLngs(d.scope.area), { color: "#2ecc71", weight: 2, dashArray: "6 4", fill: false })
    .bindTooltip(`Giấy phép ${esc(d.number)}: trần ${d.scope.ceiling_m} m${d.scope.hours ? `, ${d.scope.hours.join("–")}` : ""}`).addTo(map));
  if (scopes.length) map.fitBounds(L.featureGroup(scopes).getBounds().pad(0.05));

  // ---------- vẽ vùng ----------
  let pts = [], center = null, layer = null, busyLayer = L.layerGroup().addTo(map);
  const mode = () => main.querySelector('input[name="mode"]:checked').value;
  const draw = () => {
    if (layer) layer.remove();
    const shape = main.querySelector("#shape");
    if (mode() === "circle") {
      if (!center) { shape.textContent = "Bấm lên bản đồ để đặt tâm vùng."; return; }
      layer = L.circle(center, { radius: +f.radius_m.value || 0, color: "#ff9800", weight: 2 }).addTo(map);
      shape.textContent = `Tâm ${fmtLatLng(center.lat, center.lng)}, bán kính ${f.radius_m.value} m`;
    } else {
      layer = pts.length > 1 ? L.polygon(pts, { color: "#ff9800", weight: 2 }).addTo(map) : pts.length ? L.circleMarker(pts[0], { radius: 4, color: "#ff9800" }).addTo(map) : null;
      shape.innerHTML = pts.length ? pts.map((p, i) => `Đỉnh ${i + 1}: ${fmtLatLng(p.lat, p.lng)}`).join("<br>") : "Bấm lên bản đồ để thêm đỉnh (ít nhất 3).";
    }
  };
  map.on("click", (e) => { if (mode() === "circle") center = e.latlng; else pts.push(e.latlng); draw(); });
  // Cách nhanh trên điện thoại: lấy vị trí GPS làm tâm, vùng tròn theo bán kính (mặc định 500 m), rồi chỉnh bán kính hoặc bấm tâm khác.
  main.querySelector("#hereCircle").addEventListener("click", () => {
    const btn = main.querySelector("#hereCircle"), shape = main.querySelector("#shape");
    if (!navigator.geolocation) { shape.textContent = "Trình duyệt không hỗ trợ định vị. Bấm lên bản đồ để đặt tâm."; return; }
    btn.disabled = true; shape.textContent = "Đang lấy vị trí…";
    navigator.geolocation.getCurrentPosition((g) => {
      btn.disabled = false;
      const r = main.querySelector('input[name="mode"][value="circle"]'); r.checked = true; r.dispatchEvent(new Event("change"));
      center = L.latLng(g.coords.latitude, g.coords.longitude);
      draw(); map.fitBounds(layer.getBounds().pad(0.3));
      f.radius_m.focus();
    }, (err) => { btn.disabled = false; shape.textContent = `Không lấy được vị trí: ${err.message}. Bấm lên bản đồ để đặt tâm.`; },
    { enableHighAccuracy: true, timeout: 15000 });
  });
  main.querySelectorAll('input[name="mode"]').forEach((r) => r.addEventListener("change", () => {
    main.querySelector("#radiusBox").hidden = mode() !== "circle"; draw();
  }));
  f.radius_m.addEventListener("input", draw);
  main.querySelector("#undo").addEventListener("click", () => { pts.pop(); draw(); });
  main.querySelector("#clear").addEventListener("click", () => { pts = []; center = null; draw(); });

  // ---------- khung giờ ----------
  const wins = main.querySelector("#wins");
  const addWin = (day = tomorrow(), a = "08:00", b = "10:00") => {
    const row = document.createElement("div"); row.className = "inline win"; row.style.marginBottom = "6px";
    row.innerHTML = `<input type="date" value="${day}" style="width:auto"><input type="time" value="${a}" style="width:auto">
      <span>đến</span><input type="time" value="${b}" style="width:auto"><button type="button">Xoá</button>`;
    row.querySelector("button").addEventListener("click", () => row.remove());
    wins.append(row);
  };
  addWin();
  main.querySelector("#addWin").addEventListener("click", () => addWin());

  const body = () => {
    const b = { name: f.name.value, floor_m: +f.floor_m.value, ceiling_m: +f.ceiling_m.value,
      windows: [...wins.querySelectorAll(".win")].map((w) => { const [d, a, z] = w.querySelectorAll("input");
        return { starts_at: `${d.value}T${a.value}:00${TZ}`, ends_at: `${d.value}T${z.value}:00${TZ}` }; }) };
    if (mode() === "circle") {
      if (!center) throw new Error("chưa đặt tâm vùng");
      b.circle = { center: [center.lng, center.lat], radius_m: +f.radius_m.value };
    } else {
      if (pts.length < 3) throw new Error("vùng cần ít nhất 3 đỉnh");
      const ring = pts.map((p) => [p.lng, p.lat]); b.geometry = { type: "Polygon", coordinates: [[...ring, ring[0]]] };
    }
    return b;
  };
  const full = () => ({ ...body(), aircraft_id: f.aircraft_id.value, pilot_id: f.pilot_id.value,
    priority_group: +f.priority_group.value, bvlos: f.bvlos.checked,
    ...(+f.priority_group.value < 3 ? { priority_basis: f.priority_basis.value.trim() } : {}) });
  f.priority_group.addEventListener("change", () => {
    const claim = +f.priority_group.value < 3;
    main.querySelector("#basisBox").hidden = !claim; f.priority_basis.required = claim;
  });
  const show = (j) => {
    const r = main.querySelector("#result");
    busyLayer.clearLayers();
    r.innerHTML = `${j.problems?.length ? `<div class="alert bad"><strong>Chưa nộp được:</strong><ul>${j.problems.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
      : `<div class="alert ok">Vùng ${j.area_km2 ?? ""} km² hợp lệ.</div>`}
      ${j.warnings?.length ? `<div class="alert warn"><ul>${j.warnings.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      ${j.busy?.length ? `<div class="alert warn">Trùng giờ, không tách biệt với chuyến đã xếp: ${j.busy.map((b) => esc(b.queue_no)).join(", ")}. Nên chọn vùng hoặc giờ khác.</div>` : ""}`;
  };
  main.querySelector("#check").addEventListener("click", async () => {
    try { show(await api("/v1/area/check", { method: "POST", body: { ...body(), aircraft_id: f.aircraft_id.value } })); }
    catch (e) { show({ problems: [e.message] }); }
  });
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const id = f.edit_id.value;
    try {
      const j = id ? await api(`/v1/area/requests/${id}`, { method: "PUT", body: body() })
        : await api("/v1/area/requests", { method: "POST", body: full() });
      toast(`${id ? "Đã điều chỉnh" : "Đã nộp"} ${j.queue_no}`);
      location.hash = `#/requests/${j.id}`;
    } catch (e) { show({ problems: [e.message] }); }
  });

  // ---------- điều chỉnh yêu cầu đã nộp ----------
  main.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", async () => {
    const r = await api(`/v1/scheduling/requests/${b.dataset.edit}`);
    const a = r.area;
    f.edit_id.value = r.id; f.name.value = a.name; f.floor_m.value = a.floor_m; f.ceiling_m.value = a.ceiling_m;
    for (const k of ["aircraft_id", "pilot_id", "priority_group", "bvlos"]) f[k].disabled = true;
    main.querySelector('input[name="mode"][value="poly"]').checked = true; main.querySelector("#radiusBox").hidden = true;
    pts = ringLatLngs(a.geometry).slice(0, -1).map(([lat, lng]) => L.latLng(lat, lng)); center = null; draw();
    map.fitBounds(L.polygon(pts).getBounds().pad(0.5));
    wins.innerHTML = "";
    r.items.filter((i) => i.status === "requested" || i.status === "not_scheduled").forEach((i) => {
      const loc = (t) => new Date(new Date(t).getTime() + 7 * 3600e3).toISOString();
      addWin(loc(i.starts_at).slice(0, 10), loc(i.starts_at).slice(11, 16), loc(i.ends_at).slice(11, 16));
    });
    main.querySelector("#submit").textContent = `Lưu điều chỉnh ${r.queue_no}`;
    main.querySelector("#cancelEdit").hidden = false;
    f.scrollIntoView({ behavior: "smooth" });
  }));
  main.querySelector("#cancelEdit").addEventListener("click", () => { location.hash = "#/area"; areaPage(main, { api, esc, toast, badge, fmtTime, lists }); });
  draw();
}
