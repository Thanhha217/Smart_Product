// Candlestick chart of the SIMULATED exchange. Candles come from GET /api/sim-exchange/market, which
// builds them from matched trades only; with no trade there is no chart, never a made-up line.
// Up candles are hollow and down candles filled, so the two can be told apart without colour.
import { useState } from "react";
import { useShopText } from "../../../i18n/shop";

export const UP = "#1f9d6a";
export const DOWN = "#f0505f";
const W = 760;
const H = 240;
const VH = 56;
const PAD = { l: 8, r: 64, t: 10, b: 22 };
const SHOW = 60;

const fmt = (n, lang) => new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US").format(n);

function timeLabel(iso, interval, lang) {
  const d = new Date(iso);
  const opts = interval === "1d" ? { day: "2-digit", month: "2-digit" } : { hour: "2-digit", minute: "2-digit", hour12: false };
  return new Intl.DateTimeFormat(lang === "vi" ? "vi-VN" : "en-GB", opts).format(d);
}

// y positions for a price range; a flat range is widened so a single price sits in the middle
export function scale(candles) {
  let lo = Math.min(...candles.map((c) => c.low));
  let hi = Math.max(...candles.map((c) => c.high));
  const pad = hi === lo ? Math.max(1, hi * 0.05) : (hi - lo) * 0.08;
  lo -= pad; hi += pad;
  const top = PAD.t, bottom = H - PAD.b;
  return { lo, hi, y: (p) => bottom - ((p - lo) / (hi - lo)) * (bottom - top) };
}

export default function PriceChart({ market, interval, onInterval, lang }) {
  const st = useShopText();
  const [hover, setHover] = useState(null);
  const candles = (market?.candles || []).slice(-SHOW);
  return (
    <section className="flex flex-col min-w-0" aria-label={st("xch.chart")}>
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[#1f2c25]">
        <h2 className="text-[14px] font-semibold text-[#e6efe9]">{st("xch.chart")}</h2>
        <div role="radiogroup" aria-label={st("xch.interval")} className="flex gap-1">
          {["5m", "1h", "1d"].map((k) => (
            <button key={k} type="button" role="radio" aria-checked={interval === k} onClick={() => onInterval(k)}
              className={`rounded px-2 py-0.5 text-[12.5px] font-medium ${interval === k ? "bg-[#24352c] text-white" : "text-[#8aa596] hover:text-white"}`}>{k}</button>
          ))}
        </div>
      </div>
      {candles.length === 0 ? (
        <div className="flex h-[300px] items-center justify-center px-6 text-center text-[14px] text-[#8aa596]">{st("xch.noChart")}</div>
      ) : (
        <Plot candles={candles} interval={interval} lang={lang} hover={hover} setHover={setHover} st={st} />
      )}
    </section>
  );
}

function Plot({ candles, interval, lang, hover, setHover, st }) {
  const { lo, hi, y } = scale(candles);
  const n = candles.length;
  const slot = (W - PAD.l - PAD.r) / Math.max(n, 20);
  const body = Math.max(3, Math.min(12, slot * 0.6));
  const x = (i) => PAD.l + slot * (i + 0.5) + (Math.max(n, 20) - n) * slot;   // newest candle on the right
  const ticks = [0, 1, 2, 3].map((k) => lo + ((hi - lo) * (k + 0.5)) / 4);
  const vmax = Math.max(...candles.map((c) => c.volume_kg), 0.001);
  const every = Math.max(1, Math.ceil(n / 6));
  const h = hover !== null ? candles[hover] : null;
  return (
    <div className="relative px-1 pb-2" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block" role="img" aria-label={st("xch.chartAria", { n })}>
        {ticks.map((p) => (
          <g key={p}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(p)} y2={y(p)} stroke="#1c2922" strokeWidth="1" />
            <text x={W - PAD.r + 6} y={y(p) + 4} fontSize="11" fill="#8aa596">{fmt(Math.round(p), lang)}</text>
          </g>
        ))}
        {candles.map((c, i) => {
          const up = c.close >= c.open;
          const color = up ? UP : DOWN;
          const top = y(Math.max(c.open, c.close));
          const hgt = Math.max(1.5, Math.abs(y(c.open) - y(c.close)));
          return (
            <g key={c.start}>
              <line x1={x(i)} x2={x(i)} y1={y(c.high)} y2={y(c.low)} stroke={color} strokeWidth="1.5" />
              <rect x={x(i) - body / 2} y={top} width={body} height={hgt} rx="1"
                fill={up ? "#0e1813" : color} stroke={color} strokeWidth="1.5" />
              {i % every === 0 && <text x={x(i)} y={H - 6} fontSize="10.5" fill="#6f8a7b" textAnchor="middle">{timeLabel(c.start, interval, lang)}</text>}
              <rect x={x(i) - slot / 2} y={PAD.t} width={slot} height={H - PAD.t - PAD.b} fill="transparent"
                onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} tabIndex={-1} />
            </g>
          );
        })}
        {h && <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={H - PAD.b} stroke="#52665b" strokeDasharray="3 3" pointerEvents="none" />}
      </svg>
      <svg viewBox={`0 0 ${W} ${VH}`} className="w-full h-auto block" role="img" aria-label={st("xch.volume")}>
        <text x={PAD.l} y={11} fontSize="10.5" fill="#6f8a7b">{st("xch.volume")}</text>
        {candles.map((c, i) => {
          const vh = Math.max(1, (c.volume_kg / vmax) * (VH - 6));
          return <rect key={c.start} x={x(i) - body / 2} y={VH - vh} width={body} height={vh} rx="1" fill={hover === i ? "#8aa596" : "#3b4d43"} />;
        })}
      </svg>
      {h && (
        <div className="pointer-events-none absolute top-2 left-3 rounded-md bg-[#0b1410]/95 border border-[#2a3a31] px-2.5 py-1.5 text-[12.5px] text-[#d5e3da] font-mono" role="status">
          <div className="text-[#8aa596]">{new Date(h.start).toLocaleString(lang === "vi" ? "vi-VN" : "en-GB")}</div>
          <div>O {fmt(h.open, lang)} · H {fmt(h.high, lang)} · L {fmt(h.low, lang)} · C {fmt(h.close, lang)}</div>
          <div>{st("xch.volume")} {fmt(h.volume_kg, lang)} kg · {st("xch.tradesN", { n: h.trades })}</div>
        </div>
      )}
    </div>
  );
}
