// SAMPLE market data for the carbon credit price board (/carbon-exchange) and the symbol page.
// NOT real prices and NOT real instruments: every code except CO2E-SIM is invented for the demo,
// and every bar below is generated here, deterministically, from SEED. The pages label all of it
// "Dữ liệu mẫu / Sample data". Real figures of CO2E-SIM (matched trades on the simulated exchange)
// come only from the server and are shown separately (source "real").
//
// Calendar: every weekday from FIRST_DAY to LAST_DAY (fixed dates, so a rerun gives the same numbers
// on any day; no holiday calendar). Each session has 15-minute bars in Vietnam time (UTC+7),
// 09:00–11:30 and 13:00–15:00 (18 bars). Hourly bars and daily sessions are built from them, so the
// three views always agree. Prices in VND per tonne CO2e (tick 100 VND), volumes in kg CO2e.
//
// Model (parameters chosen for the look of the demo only, not taken from any market):
// - volatility clustering: log multiplier m_t = 0.85 m_{t-1} + 0.25 N(0,1), day vol = vol * e^m;
// - a "news" day with probability JUMP_P moves the day by ±(2–4) × vol;
// - opening gap from the previous close: 0.3 × day vol × N(0,1);
// - 15-minute returns: drift/18 + day vol × w_i × N(0,1), with a U-shaped weight w (busier at the
//   open and the close, sum of w² = 1);
// - every price stays within ±PRICE_BAND of the reference price (previous close);
// - bar high / low stretch beyond the body by 0.35 × bar vol × |N(0,1)|;
// - volume: day volume = base × e^(0.45 N) × (1 + 2 |day return| / vol), spread over the bars with
//   the same U shape and a ±30 % noise.

export const SEED = 20261214;
export const FIRST_DAY = "2026-09-14";
export const LAST_DAY = "2026-12-14";
export const OWN_SYMBOL = "CO2E-SIM";
export const BAR_MINUTES = 15;
export const PRICE_BAND = 0.07;
export const TICK = 100;
export const JUMP_P = 0.03;
// session blocks in Vietnam time, minutes after midnight
export const BLOCKS = [[9 * 60, 11 * 60 + 30], [13 * 60, 15 * 60]];
const VN_OFFSET_MIN = 7 * 60;

// start: first reference price (VND/t); vol: daily volatility; drift: daily mean log-return;
// base: typical session volume (kg)
export const SYMBOLS = [
  { code: OWN_SYMBOL, own: true, vi: "Tín chỉ CarbonSense (sàn mô phỏng)", en: "CarbonSense credit (simulated exchange)", start: 320000, vol: 0.022, drift: 0.0012, base: 42000 },
  { code: "RUNG-M", vi: "Rừng trồng (mã mẫu)", en: "Planted forest (sample code)", start: 410000, vol: 0.016, drift: 0.0006, base: 88000 },
  { code: "NGAP-M", vi: "Rừng ngập mặn (mã mẫu)", en: "Mangrove (sample code)", start: 560000, vol: 0.019, drift: 0.0009, base: 31000 },
  { code: "REDD-M", vi: "Giữ rừng tự nhiên (mã mẫu)", en: "Avoided deforestation (sample code)", start: 265000, vol: 0.027, drift: -0.0007, base: 64000 },
  { code: "LUA-M", vi: "Lúa giảm phát thải (mã mẫu)", en: "Low-emission rice (sample code)", start: 240000, vol: 0.024, drift: -0.0004, base: 120000 },
  { code: "NLMT-M", vi: "Điện mặt trời (mã mẫu)", en: "Solar power (sample code)", start: 150000, vol: 0.014, drift: -0.0008, base: 210000 },
  { code: "GIO-M", vi: "Điện gió (mã mẫu)", en: "Wind power (sample code)", start: 175000, vol: 0.015, drift: 0.0002, base: 160000 },
  { code: "TDN-M", vi: "Thủy điện nhỏ (mã mẫu)", en: "Small hydro (sample code)", start: 130000, vol: 0.013, drift: -0.0005, base: 190000 },
  { code: "BIOG-M", vi: "Khí sinh học (mã mẫu)", en: "Biogas (sample code)", start: 290000, vol: 0.02, drift: 0.0005, base: 54000 },
  { code: "METH-M", vi: "Thu hồi mê-tan chăn nuôi (mã mẫu)", en: "Livestock methane capture (sample code)", start: 335000, vol: 0.021, drift: 0.0008, base: 39000 },
  { code: "RAC-M", vi: "Thu hồi khí bãi rác (mã mẫu)", en: "Landfill gas (sample code)", start: 205000, vol: 0.021, drift: 0.0003, base: 76000 },
  { code: "BEP-M", vi: "Bếp đun cải tiến (mã mẫu)", en: "Improved cookstoves (sample code)", start: 350000, vol: 0.018, drift: -0.0002, base: 47000 },
  { code: "NUOC-M", vi: "Lọc nước hộ gia đình (mã mẫu)", en: "Household water filters (sample code)", start: 315000, vol: 0.019, drift: 0.0001, base: 28000 },
  { code: "BIOC-M", vi: "Than sinh học (mã mẫu)", en: "Biochar (sample code)", start: 1250000, vol: 0.023, drift: 0.0011, base: 9000 },
  { code: "HQNL-M", vi: "Hiệu quả năng lượng nhà máy (mã mẫu)", en: "Industrial energy efficiency (sample code)", start: 185000, vol: 0.012, drift: 0.0003, base: 140000 },
  { code: "XDIEN-M", vi: "Xe điện thay xe xăng (mã mẫu)", en: "Electric instead of petrol vehicles (sample code)", start: 225000, vol: 0.017, drift: 0.0006, base: 72000 },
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

// bar start times of one session (minutes after midnight, Vietnam time)
export function barMinutes() {
  const out = [];
  for (const [a, b] of BLOCKS) for (let m = a; m < b; m += BAR_MINUTES) out.push(m);
  return out;
}

const BARS = barMinutes();
// U-shaped intraday weight, normalised so the sum of squares is 1
const SHAPE = (() => {
  const raw = BARS.map((_, i) => 1 + 1.2 * ((2 * i) / (BARS.length - 1) - 1) ** 2);
  const norm = Math.sqrt(raw.reduce((a, w) => a + w * w, 0));
  return raw.map((w) => w / norm);
})();
const VOL_SHAPE = (() => {
  const total = SHAPE.reduce((a, w) => a + w, 0);
  return SHAPE.map((w) => w / total);
})();

const iso = (date, minute) => new Date(Date.parse(`${date}T00:00:00Z`) + (minute - VN_OFFSET_MIN) * 60000).toISOString().replace(".000Z", "Z");
const tick = (p) => Math.max(TICK, Math.round(p / TICK) * TICK);

const cache = new Map();

// 15-minute bars of one symbol: [{ start, date, open, high, low, close, volume_kg }]
export function sampleBars(code) {
  if (cache.has(code)) return cache.get(code);
  const s = SYMBOLS.find((x) => x.code === code);
  if (!s) return [];
  const rand = prng(SEED ^ hash(code));
  let ref = s.start;
  let m = 0;
  const bars = [];
  for (const date of sessionDays()) {
    m = 0.85 * m + 0.25 * normal(rand);
    const dayVol = s.vol * Math.exp(Math.max(-1, Math.min(1, m)));
    const jump = rand() < JUMP_P ? (rand() < 0.5 ? -1 : 1) * (2 + 2 * rand()) * s.vol : 0;
    const lo = ref * (1 - PRICE_BAND), hi = ref * (1 + PRICE_BAND);
    const clamp = (p) => Math.min(hi, Math.max(lo, p));
    let logP = Math.log(clamp(ref * Math.exp(0.3 * dayVol * normal(rand))));
    const dayVolume = s.base * Math.exp(0.45 * normal(rand));
    const path = [];
    BARS.forEach((_, i) => {
      const open = Math.exp(logP);
      logP += s.drift / BARS.length + jump / BARS.length + dayVol * SHAPE[i] * normal(rand);
      logP = Math.log(clamp(Math.exp(logP)));
      path.push({ open, close: Math.exp(logP), sigma: dayVol * SHAPE[i] });
    });
    const dayMove = Math.abs(Math.log(path[path.length - 1].close / ref));
    const volume = dayVolume * (1 + (2 * dayMove) / s.vol);
    path.forEach((p, i) => {
      const open = tick(clamp(p.open)), close = tick(clamp(p.close));
      const high = tick(clamp(Math.max(p.open, p.close) * (1 + 0.35 * p.sigma * Math.abs(normal(rand)))));
      const low = tick(clamp(Math.min(p.open, p.close) * (1 - 0.35 * p.sigma * Math.abs(normal(rand)))));
      const volume_kg = Math.max(10, Math.round((volume * VOL_SHAPE[i] * (0.7 + 0.6 * rand())) / 10) * 10);
      bars.push({ start: iso(date, BARS[i]), date, open, high: Math.max(high, open, close), low: Math.min(low, open, close), close, volume_kg });
    });
    ref = bars[bars.length - 1].close;
  }
  cache.set(code, bars);
  return bars;
}

// merge consecutive bars that share a key into one OHLC bar
function merge(bars, keyOf) {
  const out = [];
  for (const b of bars) {
    const k = keyOf(b);
    const cur = out[out.length - 1];
    if (cur && cur.key === k) {
      cur.high = Math.max(cur.high, b.high);
      cur.low = Math.min(cur.low, b.low);
      cur.close = b.close;
      cur.volume_kg += b.volume_kg;
    } else {
      out.push({ ...b, key: k });
    }
  }
  return out.map(({ key, ...b }) => b);   // eslint-disable-line no-unused-vars
}

// hourly bars (Vietnam time; 11:00 holds 11:00–11:30)
export function sampleHourly(code) {
  const key = `${code}|1h`;
  if (!cache.has(key)) cache.set(key, merge(sampleBars(code), (b) => b.start.slice(0, 13)));
  return cache.get(key);
}

// daily sessions: [{ start, date, open, high, low, close, volume_kg }]
export function sampleSessions(code) {
  const key = `${code}|1d`;
  if (!cache.has(key)) cache.set(key, merge(sampleBars(code), (b) => b.date));
  return cache.get(key);
}

export function sampleCandles(code, interval) {
  if (interval === "15m") return sampleBars(code);
  if (interval === "1h") return sampleHourly(code);
  return sampleSessions(code);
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
