// Bản đồ vệ tinh dùng chung (bay khu vực ngoài hành lang): ảnh vệ tinh + lớp địa giới, địa danh; ô toạ độ con trỏ;
// nút "Vị trí của tôi" (định vị của trình duyệt). Nguồn ảnh lấy từ /portal/config.json (cấu hình map_* của B1).
import * as L from "./vendor/leaflet/leaflet-src.esm.js";

export { L };

const pad = (n, w = 2) => String(n).padStart(w, "0");
export function dms(v, pos, neg) {
  const h = v >= 0 ? pos : neg; const a = Math.abs(v);
  let d = Math.floor(a), m = Math.floor((a - d) * 60), s = (a - d - m / 60) * 3600;
  if (s >= 59.95) { m += 1; s = 0; } if (m >= 60) { d += 1; m = 0; }
  return `${d}°${pad(m)}'${s.toFixed(1).padStart(4, "0")}"${h}`;
}
export const fmtLatLng = (lat, lng) => `${lat.toFixed(6)}, ${lng.toFixed(6)} · ${dms(lat, "N", "S")} ${dms(lng, "E", "W")}`;

let cfg = null;
async function mapConfig() {
  if (!cfg) cfg = (await (await fetch("/portal/config.json")).json()).map || {};
  return cfg;
}

// Tạo bản đồ trong `el`. Trả { map, coords } — coords là ô hiển thị toạ độ (con trỏ hoặc vị trí hiện tại).
export async function satMap(el, { center = [11.35, 106.3], zoom = 10 } = {}) {
  const c = await mapConfig();
  const map = L.map(el, { center, zoom, doubleClickZoom: false });
  if (c.satellite) L.tileLayer(c.satellite, { maxZoom: 19, attribution: c.attribution || "" }).addTo(map);
  if (c.boundaries) L.tileLayer(c.boundaries, { maxZoom: 19, opacity: 0.9 }).addTo(map);
  L.control.scale({ imperial: false }).addTo(map);

  const Coords = L.Control.extend({
    onAdd() {
      const d = L.DomUtil.create("div", "satmap-coords");
      d.innerHTML = `<div data-k="cursor">Di chuột trên bản đồ để xem toạ độ</div><div data-k="me"></div>
        <button type="button" data-k="locate">Vị trí của tôi</button>`;
      L.DomEvent.disableClickPropagation(d);
      return d;
    },
  });
  const ctl = new Coords({ position: "bottomleft" }).addTo(map);
  const box = ctl.getContainer();
  const cur = box.querySelector('[data-k="cursor"]'), meEl = box.querySelector('[data-k="me"]');
  map.on("mousemove", (e) => { cur.textContent = `Con trỏ: ${fmtLatLng(e.latlng.lat, e.latlng.lng)}`; });
  let meMarker = null, meCircle = null;
  box.querySelector('[data-k="locate"]').addEventListener("click", () => {
    if (!navigator.geolocation) { meEl.textContent = "Trình duyệt không hỗ trợ định vị"; return; }
    meEl.textContent = "Đang lấy vị trí…";
    navigator.geolocation.getCurrentPosition((p) => {
      const ll = [p.coords.latitude, p.coords.longitude];
      meEl.textContent = `Vị trí hiện tại: ${fmtLatLng(ll[0], ll[1])} (±${Math.round(p.coords.accuracy)} m)`;
      if (meMarker) { meMarker.remove(); meCircle.remove(); }
      meCircle = L.circle(ll, { radius: p.coords.accuracy, color: "#4aa3ff", weight: 1, fillOpacity: 0.15 }).addTo(map);
      meMarker = L.circleMarker(ll, { radius: 6, color: "#fff", weight: 2, fillColor: "#1e88e5", fillOpacity: 1 }).addTo(map);
      map.setView(ll, Math.max(map.getZoom(), 15));
    }, (err) => { meEl.textContent = `Không lấy được vị trí: ${err.message}`; }, { enableHighAccuracy: true, timeout: 15000 });
  });
  window.__b1map = map; // cho kiểm thử giao diện tự động
  return { map, coords: box };
}

// GeoJSON [lon, lat] → Leaflet [lat, lon]
export const ringLatLngs = (geometry) => geometry.coordinates[0].map(([x, y]) => [y, x]);
