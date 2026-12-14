// SAMPLE market data for the carbon credit price board (/carbon-exchange) and the symbol page.
// NOT real prices and NOT real instruments: every code except CO2E-SIM is invented for the demo,
// and every session below is generated here, deterministically, from SEED. The pages label all
// of it "Dữ liệu mẫu / Sample data". Real figures of CO2E-SIM (matched trades on the simulated
// exchange) come only from the server and are shown separately (source "real").
//
// Sessions: every weekday from FIRST_DAY to LAST_DAY (fixed dates, so a rerun gives the same
// numbers on any day). No holiday calendar is applied. Prices in VND per kg CO2e, volumes in kg.
// Model: daily log-return = drift + vol * N(0,1); open gaps from the previous close by
// 0.3 * vol * N(0,1); high / low stretch beyond the body by 0.5 * vol * |N(0,1)|;
// volume = base * exp(0.45 * N(0,1)). The parameters are chosen for the look of the demo only.

export const SEED = 20261214;
export const FIRST_DAY = "2026-09-14";
export const LAST_DAY = "2026-12-11";
export const OWN_SYMBOL = "CO2E-SIM";

// start: first reference price (VND/kg); vol: daily volatility; drift: daily mean log-return;
// base: typical session volume (kg)
export const SYMBOLS = [
  { code: OWN_SYMBOL, own: true, vi: "Tín chỉ CarbonSense (sàn mô phỏng)", en: "CarbonSense credit (simulated exchange)", start: 320, vol: 0.022, drift: 0.0012, base: 42000 },
  { code: "RUNG-M", vi: "Rừng trồng (mã mẫu)", en: "Planted forest (sample code)", start: 410, vol: 0.016, drift: 0.0006, base: 88000 },
  { code: "NGAP-M", vi: "Rừng ngập mặn (mã mẫu)", en: "Mangrove (sample code)", start: 560, vol: 0.019, drift: 0.0009, base: 31000 },
  { code: "LUA-M", vi: "Lúa giảm phát thải (mã mẫu)", en: "Low-emission rice (sample code)", start: 240, vol: 0.024, drift: -0.0004, base: 120000 },
  { code: "NLMT-M", vi: "Điện mặt trời (mã mẫu)", en: "Solar power (sample code)", start: 150, vol: 0.014, drift: -0.0008, base: 210000 },
  { code: "GIO-M", vi: "Điện gió (mã mẫu)", en: "Wind power (sample code)", start: 175, vol: 0.015, drift: 0.0002, base: 160000 },
  { code: "BIOG-M", vi: "Khí sinh học (mã mẫu)", en: "Biogas (sample code)", start: 290, vol: 0.02, drift: 0.0005, base: 54000 },
  { code: "BEP-M", vi: "Bếp đun cải tiến (mã mẫu)", en: "Improved cookstoves (sample code)", start: 350, vol: 0.018, drift: -0.0002, base: 47000 },
  { code: "RAC-M", vi: "Thu hồi khí bãi rác (mã mẫu)", en: "Landfill gas (sample code)", start: 205, vol: 0.021, drift: 0.0003, base: 76000 },
  { code: "TDN-M", vi: "Thủy điện nhỏ (mã mẫu)", en: "Small hydro (sample code)", start: 130, vol: 0.013, drift: -0.0005, base: 190000 },
];

// mulberry32: small seeded PRNG, same sequence on every browser
function prng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function hash(text) {
  let h = 2166136261;
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  return h;
}

// Box-Muller from two uniforms
function normal(rand) {
  const u = Math.max(rand(), 1e-12);
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * rand());
}

export function sessionDays(first = FIRST_DAY, last = LAST_DAY) {
  const out = [];
  const end = Date.parse(`${last}T00:00:00Z`);
  for (let t = Date.parse(`${first}T00:00:00Z`); t <= end; t += 86400000) {
    const wd = new Date(t).getUTCDay();
    if (wd !== 0 && wd !== 6) out.push(new Date(t).toISOString().slice(0, 10));
  }
  return out;
}

const cache = new Map();

// Daily OHLC sessions of one symbol: [{ start, date, open, high, low, close, volume_kg }]
export function sampleSessions(code) {
  if (cache.has(code)) return cache.get(code);
  const s = SYMBOLS.find((x) => x.code === code);
  if (!s) return [];
  const rand = prng(SEED ^ hash(code));
  let prev = s.start;
  const rows = sessionDays().map((date) => {
    const open = Math.max(1, Math.round(prev * Math.exp(0.3 * s.vol * normal(rand))));
    const close = Math.max(1, Math.round(prev * Math.exp(s.drift + s.vol * normal(rand))));
    const high = Math.round(Math.max(open, close) * (1 + 0.5 * s.vol * Math.abs(normal(rand))));
    const low = Math.max(1, Math.round(Math.min(open, close) * (1 - 0.5 * s.vol * Math.abs(normal(rand)))));
    const volume_kg = Math.round(s.base * Math.exp(0.45 * normal(rand)) / 10) * 10;
    prev = close;
    return { start: `${date}T02:00:00Z`, date, open, high, low, close, volume_kg };
  });
  cache.set(code, rows);
  return rows;
}

// Board row of one symbol: last session against the previous close (reference price)
export function boardRow(code) {
  const rows = sampleSessions(code);
  const meta = SYMBOLS.find((x) => x.code === code);
  if (!rows.length || !meta) return null;
  const last = rows[rows.length - 1];
  const ref = rows.length > 1 ? rows[rows.length - 2].close : meta.start;
  const change = last.close - ref;
  return {
    code, own: Boolean(meta.own), vi: meta.vi, en: meta.en, date: last.date,
    ref, open: last.open, high: last.high, low: last.low, close: last.close,
    change, change_pct: Math.round((change / ref) * 10000) / 100, volume_kg: last.volume_kg,
    high_3m: Math.max(...rows.map((r) => r.high)), low_3m: Math.min(...rows.map((r) => r.low)),
    closes: rows.map((r) => r.close),
  };
}

export function boardRows() {
  return SYMBOLS.map((s) => boardRow(s.code));
}
