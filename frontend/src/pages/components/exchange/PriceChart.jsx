// Candlestick chart (white / black theme) for the carbon price pages. It draws only the candles it is
// given: sample sessions (lib/sampleMarket.js, labelled by the page) or the simulated exchange's
// candles from GET /api/sim-exchange/market (matched trades only; none → no chart, never a made-up line).
// Up candles are hollow and down candles filled, so the two can be told apart without colour.
// Crosshair: a price label follows the pointer on the right axis; a dashed line marks the last price.
import { useRef, useState } from "react";
import { useShopText } from "../../../i18n/shop";

export const UP = "#0a8f4e";
export const DOWN = "#d6262f";
export const REF = "#b88700";
const INK = "#111111";
const MUTED = "#6b6b6b";
const GRID = "#ededed";
const W = 720;
const H = 320;
const VH = 60;
const PAD = { l: 6, r: 74, t: 12, b: 26 };
const SHOW = 90;
const MIN_GAP = 64;   // chart units between two time labels

const fmt = (n, lang) => new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US", { maximumFractionDigits: 3 }).format(n);

const TZ = "Asia/Ho_Chi_Minh";

// axis label: the date for daily bars or for intraday bars spread over several days, else the time
function timeLabel(iso, interval, lang, manyDays = false) {
  const opts = interval === "1d" || manyDays ? { day: "2-digit", month: "2-digit" } : { hour: "2-digit", minute: "2-digit", hour12: false };
  return new Intl.DateTimeFormat(lang === "vi" ? "vi-VN" : "en-GB", { ...opts, timeZone: TZ }).format(new Date(iso));
}

// y positions for a price range; a flat range is widened so a single price sits in the middle
export function scale(candles, h = H) {
  let lo = Math.min(...candles.map((c) => c.low));
  let hi = Math.max(...candles.map((c) => c.high));
  const pad = hi === lo ? Math.max(1, hi * 0.05) : (hi - lo) * 0.08;
  lo -= pad; hi += pad;
  const top = PAD.t, bottom = h - PAD.b;
  return {
    lo, hi,
    y: (p) => bottom - ((p - lo) / (hi - lo)) * (bottom - top),
    price: (yy) => lo + ((bottom - yy) / (bottom - top)) * (hi - lo),
  };
}

export default function PriceChart({ candles: all, last = null, interval = "1d", lang, title, controls = null, emptyText, max = SHOW }) {
  const st = useShopText();
  const candles = (all || []).slice(-max);
  return (
    <section className="flex flex-col min-w-0" aria-label={title || st("xch.chart")}>
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b border-[#e5e5e5]">
        <h2 className="text-[14px] font-semibold text-[#111]">{title || st("xch.chart")}</h2>
        {controls}
      </div>
      {candles.length === 0 ? (
        <div className="flex h-[360px] items-center justify-center px-6 text-center text-[14px] text-[#6b6b6b]">{emptyText || st("xch.noChart")}</div>
      ) : (
        <Plot candles={candles} last={last ?? candles[candles.length - 1].close} interval={interval} lang={lang} st={st} />
      )}
    </section>
  );
}

function Plot({ candles, last, interval, lang, st }) {
  const [hover, setHover] = useState(null);       // candle index under the pointer
  const [py, setPy] = useState(null);             // pointer y in chart units
  const svg = useRef(null);
  const { lo, hi, y, price } = scale(candles);
  const n = candles.length;
  const slots = Math.max(n, 30);
  const slot = (W - PAD.l - PAD.r) / slots;
  const body = Math.max(1, Math.min(14, slot * 0.62));
  const wick = slot < 3 ? 1 : 1.5;
  const manyDays = interval !== "1d" && Date.parse(candles[n - 1].start) - Date.parse(candles[0].start) > 2 * 86400000;
  const x = (i) => PAD.l + slot * (i + 0.5 + (slots - n));   // newest candle on the right
  const ticks = [0, 1, 2, 3, 4].map((k) => lo + ((hi - lo) * (k + 0.5)) / 5);
  const vmax = Math.max(...candles.map((c) => c.volume_kg || 0), 0.001);
  // time labels at least MIN_GAP apart, counted from the newest candle so the latest time always shows
  const labelled = new Set();
  for (let i = n - 1, lastX = Infinity; i >= 0; i -= 1) {
    if (lastX - x(i) >= MIN_GAP) { labelled.add(i); lastX = x(i); }
  }
  const nearLast = (p) => last !== null && last !== undefined && Math.abs(y(p) - y(last)) < 16;
  const h = hover !== null ? candles[hover] : null;
  const lastC = candles[n - 1];
  const lastColor = lastC.close >= lastC.open ? UP : DOWN;
  const showLast = last !== null && last !== undefined && last >= lo && last <= hi;

  const move = (e) => {
    const r = svg.current?.getBoundingClientRect();
    if (!r || r.width === 0) return;
    const ux = ((e.clientX - r.left) / r.width) * W;
    const uy = ((e.clientY - r.top) / r.height) * H;
    if (uy < PAD.t || uy > H - PAD.b || ux > W - PAD.r) { setPy(null); return; }
    setPy(uy);
    const i = Math.floor((ux - PAD.l) / slot) - (slots - n);
    setHover(i >= 0 && i < n ? i : null);
  };
  const leave = () => { setHover(null); setPy(null); };
  const tag = (yy, text, fill, ink = "#fff") => (
    <g pointerEvents="none">
      <rect x={W - PAD.r + 2} y={yy - 10} width={PAD.r - 4} height={20} rx="2" fill={fill} />
      <text x={W - PAD.r + 6} y={yy + 4.5} fontSize="12.5" fill={ink} fontFamily="ui-monospace, monospace">{text}</text>
    </g>
  );

  return (
    <div className="relative px-1 pb-1">
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block cursor-crosshair touch-none" role="img"
        aria-label={st("xch.chartAria", { n })} onMouseMove={move} onMouseLeave={leave}>
        {ticks.map((p) => (
          <g key={p}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(p)} y2={y(p)} stroke={GRID} strokeWidth="1" />
            {!nearLast(p) && <text x={W - PAD.r + 6} y={y(p) + 4} fontSize="12.5" fill={MUTED} fontFamily="ui-monospace, monospace">{fmt(Math.round(p), lang)}</text>}
          </g>
        ))}
        {candles.map((c, i) => labelled.has(i) && (
          <text key={c.start} x={x(i)} y={H - 7} fontSize="12" fill={MUTED} textAnchor="middle">{timeLabel(c.start, interval, lang, manyDays)}</text>
        ))}
        {showLast && <line x1={PAD.l} x2={W - PAD.r} y1={y(last)} y2={y(last)} stroke={lastColor} strokeDasharray="2 3" strokeWidth="1" />}
        {candles.map((c, i) => {
          const up = c.close >= c.open;
          const color = up ? UP : DOWN;
          const top = y(Math.max(c.open, c.close));
          const hgt = Math.max(1.5, Math.abs(y(c.open) - y(c.close)));
          return (
            <g key={c.start} pointerEvents="none">
              <line x1={x(i)} x2={x(i)} y1={y(c.high)} y2={y(c.low)} stroke={color} strokeWidth={wick} />
              <rect x={x(i) - body / 2} y={top} width={body} height={hgt} rx={body > 3 ? 1 : 0} fill={up ? "#ffffff" : color} stroke={color} strokeWidth={wick} />
            </g>
          );
        })}
        {h && <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={H - PAD.b} stroke="#9a9a9a" strokeDasharray="3 3" pointerEvents="none" />}
        {py !== null && <line x1={PAD.l} x2={W - PAD.r} y1={py} y2={py} stroke="#9a9a9a" strokeDasharray="3 3" pointerEvents="none" />}
        {showLast && tag(y(last), fmt(last, lang), lastColor)}
        {py !== null && tag(py, fmt(Math.round(price(py)), lang), INK)}
      </svg>
      <svg viewBox={`0 0 ${W} ${VH}`} className="w-full h-auto block" role="img" aria-label={st("xch.volume")}>
        <text x={PAD.l} y={13} fontSize="12" fill={MUTED}>{st("xch.volume")}</text>
        {candles.map((c, i) => {
          const vh = Math.max(1, ((c.volume_kg || 0) / vmax) * (VH - 16));
          const up = c.close >= c.open;
          return <rect key={c.start} x={x(i) - body / 2} y={VH - vh} width={body} height={vh} rx="1"
            fill={up ? UP : DOWN} opacity={hover === i ? 0.9 : 0.4} />;
        })}
      </svg>
      {h && (
        <div className="pointer-events-none absolute top-2 left-3 rounded-md bg-white/95 border border-[#d4d4d4] shadow-sm px-2.5 py-1.5 text-[12px] text-[#111] font-mono" role="status">
          <div className="text-[#6b6b6b]">{interval === "1d" ? new Date(h.start).toLocaleDateString(lang === "vi" ? "vi-VN" : "en-GB", { timeZone: TZ }) : new Date(h.start).toLocaleString(lang === "vi" ? "vi-VN" : "en-GB", { timeZone: TZ, hour12: false })}</div>
          <div>{st("sym.ohlc", { o: fmt(h.open, lang), h: fmt(h.high, lang), l: fmt(h.low, lang) })} <span style={{ color: h.close >= h.open ? UP : DOWN }}>{fmt(h.close, lang)}</span></div>
          <div>{st("xch.volume")} {fmt(h.volume_kg || 0, lang)} kg{h.trades !== undefined ? ` · ${st("xch.tradesN", { n: h.trades })}` : ""}</div>
        </div>
      )}
    </div>
  );
}
