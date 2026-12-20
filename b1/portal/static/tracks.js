// Trình diễn vết chuyến bay trên bản đồ trực tiếp, theo cách màn hình radar ATC làm:
// nhãn mục tiêu nhiều dòng, vệt lịch sử, vector dự báo, ba trạng thái vết (sống, ngoại suy, mất).
// Chỉ dùng dữ liệu đã có trong luồng /v1/live/stream, không gọi API riêng.

export const COAST_S = 2;      // quá 2 giây không có mẫu: ngoại suy (bằng ngưỡng TELEMETRY_STALE của máy chủ)
export const LOST_S = 15;      // quá 15 giây: mất vết (mốc "suy giảm" của đặc tả §4.5)
export const PREDICT_S = 30;   // độ dài vector dự báo mặc định; người trực chọn 30, 60 hoặc 120 giây
export const TRAIL_N = 10;     // số điểm vệt lịch sử
export const TRAIL_DT_S = 2;   // khoảng cách tối thiểu giữa hai điểm vệt: 10 điểm phủ 20 giây

const R = 6_371_000;

// Vị trí cách (lon, lat) một đoạn d mét theo hướng brg độ (từ bắc, theo chiều kim đồng hồ).
export function offset(lon, lat, brg, d) {
  const a = (brg || 0) * Math.PI / 180;
  const dLat = (d * Math.cos(a)) / R * 180 / Math.PI;
  const dLon = (d * Math.sin(a)) / (R * Math.cos(lat * Math.PI / 180)) * 180 / Math.PI;
  return [lon + dLon, lat + dLat];
}

export function trackState(f) {
  const age = f.age_s ?? 0;
  return age > LOST_S ? "lost" : age > COAST_S ? "coast" : "live";
}

// Vệt lịch sử: mỗi chuyến giữ TRAIL_N điểm gần nhất, cách nhau ít nhất TRAIL_DT_S giây theo giờ nguồn.
export class Trails {
  constructor() { this.m = new Map(); }
  add(flights) {
    const seen = new Set();
    for (const f of flights) {
      if (f.lon == null || f.lat == null) continue;
      seen.add(f.flight_id);
      const t = Date.parse(f.t_source);
      const pts = this.m.get(f.flight_id) || [];
      const last = pts.at(-1);
      if (!last || (Number.isFinite(t) && t - last.t >= TRAIL_DT_S * 1000)) {
        pts.push({ t, lon: f.lon, lat: f.lat });
        if (pts.length > TRAIL_N + 1) pts.shift();
        this.m.set(f.flight_id, pts);
      }
    }
    for (const k of [...this.m.keys()]) if (!seen.has(k)) this.m.delete(k);
  }
  // Các điểm cũ, không gồm vị trí hiện tại.
  get(id, cur) {
    return (this.m.get(id) || []).filter((p) => p.lon !== cur.lon || p.lat !== cur.lat).slice(-TRAIL_N);
  }
}

export function trend(vs) {
  if (vs == null) return "";
  return vs > 0.5 ? "▲" : vs < -0.5 ? "▼" : "–";
}

const n0 = (x) => x == null ? "—" : String(Math.round(x));
const n1 = (x) => x == null ? "—" : x.toFixed(1).replace(".", ",");

// Các dòng của nhãn mục tiêu. Dòng đầu là định danh (theo ICAO Doc 4444: định danh ở dòng trên, bên trái).
export function labelLines(f, expanded) {
  const st = trackState(f);
  const lines = [
    f.request_ref || f.uas_id,
    `${n0(f.alt_agl)} m ${trend(f.vertical_speed)} ${n1(f.ground_speed)} m/s`,
    st === "live" ? `Km ${n1(f.km)}` : st === "coast" ? `Ngoại suy ${n0(f.age_s)} s` : `Mất vết ${n0(f.age_s)} s`,
  ];
  if (expanded) {
    lines.push(`Lệch ${n0(f.lateral_m)} m · Km ${n1(f.km)}`,
               `Pin ${f.battery_pct != null ? n0(f.battery_pct) + "%" : "—"} · ${f.c2 || "—"}`,
               `Trạm ${f.station || "—"} · ${f.uas_id}`);
  }
  return lines;
}
