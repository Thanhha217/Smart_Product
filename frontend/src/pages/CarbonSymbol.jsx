// /carbon-exchange/:code — one code of the price board (white / black theme, read only: no buy or
// sell button). It shows each session's opening and closing price on a candlestick chart and in a
// session table. Source "sample": lib/sampleMarket.js, labelled. For this project's own code
// (CO2E-SIM) the source can switch to "real": candles and the 24 h ticker built by the server from
// matched trades of the simulated exchange (GET /api/sim-exchange/market), nothing filled in.
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useI18n } from "../i18n/LanguageContext";
import { useShopText } from "../i18n/shop";
import { OWN_SYMBOL, SYMBOLS, boardRow, sampleCandles, sampleSessions } from "../lib/sampleMarket";
import { SampleNote, fmtDay, fmtNum, signed, tone } from "./CarbonBoard";
import PriceChart, { DOWN, REF, UP } from "./components/exchange/PriceChart";
import PhoneWallet from "./components/exchange/PhoneWallet";

// period → number of sessions; which bar sizes each period offers (15-minute bars over 3 months
// would be too thin to read)
const RANGES = { "1w": 5, "1m": 22, "3m": Infinity };
export const INTERVALS = { "1w": ["15m", "1h", "1d"], "1m": ["15m", "1h", "1d"], "3m": ["1h", "1d"] };
const CHART_MAX = 400;

// sample bars of the last `sessions` sessions
export function inRange(candles, days, sessions) {
  const keep = new Set(days.slice(-Math.min(days.length, sessions)));
  return candles.filter((c) => keep.has(c.date));
}

function Toggle({ value, options, onChange, label }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex rounded-md border border-[#bdbdbd] p-0.5">
      {options.map(([k, text]) => (
        <button key={k} type="button" role="radio" aria-checked={value === k} onClick={() => onChange(k)}
          className={`rounded px-2.5 py-1 text-[12.5px] font-medium ${value === k ? "bg-[#111] text-white" : "text-[#444] hover:text-[#111]"}`}>{text}</button>
      ))}
    </div>
  );
}

// sessions (or real candles) as table rows, newest first, each against the previous close
export function sessionRows(candles) {
  return candles.map((c, i) => {
    const ref = i > 0 ? candles[i - 1].close : null;
    return { ...c, ref, change: ref === null ? null : c.close - ref, change_pct: ref === null ? null : Math.round(((c.close - ref) / ref) * 10000) / 100 };
  }).reverse();
}

function Stat({ label, value, color = "#111" }) {
  return (
    <div>
      <div className="text-[11.5px] text-[#6b6b6b]">{label}</div>
      <div className="font-mono text-[14px] font-semibold" style={{ color }}>{value}</div>
    </div>
  );
}

function RealView({ lang, st, interval, setInterval: setIv, controls }) {
  const [state, setState] = useState({ status: "loading", market: null, book: null });
  useEffect(() => {
    let alive = true;
    const load = () => Promise.all([api.getSimMarket(interval), api.getSimBook()])
      .then(([market, book]) => alive && setState({ status: "success", market, book }))
      .catch(() => alive && setState((s) => ({ ...s, status: s.market ? "success" : "error" })));
    load();
    const t = setInterval(load, 10000);
    return () => { alive = false; clearInterval(t); };
  }, [interval]);
  if (state.status === "loading") return <div className="h-64 rounded-lg bg-[#f5f5f5] animate-pulse" aria-busy="true" />;
  if (state.status === "error") return <p role="alert" className="rounded-lg border border-[#d4d4d4] p-3 text-[13.5px] text-[#d6262f]">{st("sym.realError")}</p>;
  const m = state.market || {};
  const trades = state.book?.trades || [];
  const ch = m.change_24h_pct;
  return (
    <div className="flex flex-col gap-3">
      <p role="note" className="rounded-md border border-[#d4d4d4] bg-[#f5f5f5] px-3 py-2 text-[12.5px] text-[#111]">{st("sym.realNote")}</p>
      <div className="flex flex-wrap gap-x-6 gap-y-2 rounded-lg border border-[#d4d4d4] px-3 py-2">
        <Stat label={st("xch.t.last")} value={fmtNum(m.last_price_vnd_per_kg, lang, 3)} color={ch > 0 ? UP : ch < 0 ? DOWN : "#111"} />
        <Stat label={st("xch.t.change")} value={ch === null || ch === undefined ? "–" : `${signed(ch, lang)}%`} color={ch > 0 ? UP : ch < 0 ? DOWN : "#111"} />
        <Stat label={st("xch.t.high")} value={fmtNum(m.high_24h, lang, 3)} />
        <Stat label={st("xch.t.low")} value={fmtNum(m.low_24h, lang, 3)} />
        <Stat label={st("xch.t.volume")} value={`${fmtNum(m.volume_24h_kg, lang, 3)} kg`} />
        <Stat label={st("xch.t.trades")} value={fmtNum(m.trades_24h, lang)} />
      </div>
      <div className="rounded-lg border border-[#d4d4d4]">
        <PriceChart candles={m.candles || []} last={m.last_price_vnd_per_kg} interval={interval} lang={lang} title={st("xch.chart")}
          controls={<div className="flex flex-wrap gap-2">{controls}<Toggle value={interval} onChange={setIv} label={st("xch.interval")} options={["5m", "1h", "1d"].map((k) => [k, k])} /></div>} />
      </div>
      <SessionTable rows={sessionRows(m.candles || [])} lang={lang} st={st} daily={interval === "1d"} />
      <section className="rounded-lg border border-[#d4d4d4]" aria-label={st("xch.trades")}>
        <h2 className="border-b border-[#e5e5e5] px-3 py-2 text-[14px] font-semibold">{st("xch.trades")}</h2>
        {trades.length === 0 ? <p className="p-3 text-[13px] text-[#6b6b6b]">{st("xch.noTrade")}</p> : (
          <ul className="divide-y divide-[#eee] text-[13px] font-mono">
            {trades.slice(0, 15).map((t) => (
              <li key={t.serial} className="grid grid-cols-3 px-3 py-1">
                <Link to={`/carbon-registry/${encodeURIComponent(t.serial)}`} style={{ color: t.taker_side === "sell" ? DOWN : t.taker_side === "buy" ? UP : "#111" }}>
                  {fmtNum(t.price_vnd_per_kg, lang, 3)}{t.taker_side === "sell" ? " ↓" : t.taker_side === "buy" ? " ↑" : ""}
                </Link>
                <span className="text-right">{fmtNum(t.amount_kg, lang, 3)} kg</span>
                <span className="text-right text-[#6b6b6b]">{new Date(t.at).toLocaleString(lang === "vi" ? "vi-VN" : "en-GB", { hour12: false })}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function SessionTable({ rows, lang, st, daily = true }) {
  const th = "px-2 py-2 text-right font-semibold whitespace-nowrap";
  const td = "px-2 py-1.5 text-right font-mono whitespace-nowrap";
  return (
    <section className="rounded-lg border border-[#d4d4d4] min-w-0" aria-label={st("sym.sessions")}>
      <h2 className="border-b border-[#e5e5e5] px-3 py-2 text-[14px] font-semibold">{st("sym.sessions")}</h2>
      {rows.length === 0 ? <p className="p-3 text-[13px] text-[#6b6b6b]">{st("xch.noTrade")}</p> : (
        <div className="max-h-[420px] overflow-auto">
          <table className="w-full text-[13px]">
            <thead className="sticky top-0 bg-[#111] text-[12px] text-white">
              <tr>
                <th className="px-2 py-2 text-left font-semibold">{st(daily ? "sym.col.date" : "xch.col.time")}</th>
                <th className={th}>{st("board.col.open")}</th>
                <th className={th}>{st("board.col.close")}</th>
                <th className={th}>{st("board.col.high")}</th>
                <th className={th}>{st("board.col.low")}</th>
                <th className={th}>+/-</th>
                <th className={th}>%</th>
                <th className={th}>{st("board.col.volume")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const c = r.ref === null ? (r.close >= r.open ? UP : DOWN) : tone(r.close, r.ref);
                return (
                  <tr key={r.start} className="border-t border-[#eee]">
                    <td className="px-2 py-1.5 text-left font-mono whitespace-nowrap">
                      {daily ? fmtDay((r.date || r.start).slice(0, 10), lang) : new Date(r.start).toLocaleString(lang === "vi" ? "vi-VN" : "en-GB", { hour12: false })}
                    </td>
                    <td className={td}>{fmtNum(r.open, lang, 3)}</td>
                    <td className={`${td} font-bold`} style={{ color: c }}>{fmtNum(r.close, lang, 3)}</td>
                    <td className={td}>{fmtNum(r.high, lang, 3)}</td>
                    <td className={td}>{fmtNum(r.low, lang, 3)}</td>
                    <td className={td} style={{ color: c }}>{r.change === null ? "–" : signed(r.change, lang, 3)}</td>
                    <td className={td} style={{ color: c }}>{r.change_pct === null ? "–" : `${signed(r.change_pct, lang)}%`}</td>
                    <td className={td}>{fmtNum(r.volume_kg, lang, 3)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default function CarbonSymbol() {
  const { code: raw } = useParams();
  const code = decodeURIComponent(raw || "").toUpperCase();
  const { lang } = useI18n();
  const st = useShopText();
  const meta = SYMBOLS.find((s) => s.code === code);
  const own = code === OWN_SYMBOL;
  const [source, setSource] = useState("sample");
  const [range, setRangeRaw] = useState("3m");
  const [interval, setIv] = useState("1d");
  const [sampleIv, setSampleIv] = useState("1h");
  const setRange = (r) => { setRangeRaw(r); if (!INTERVALS[r].includes(sampleIv)) setSampleIv("1h"); };
  const row = useMemo(() => (meta ? boardRow(code) : null), [code, meta]);
  const sessions = useMemo(() => (meta ? sampleSessions(code) : []), [code, meta]);

  if (!meta) {
    return (
      <main className="page-wrap flex flex-col gap-3 max-w-3xl">
        <p className="rounded-xl border border-[#d4d4d4] bg-white p-4 text-[15px] text-[#111]">{st("sym.unknown", { code })}</p>
        <Link to="/carbon-exchange" className="underline text-[#111]">← {st("sym.back")}</Link>
      </main>
    );
  }

  const days = sessions.map((d) => d.date);
  const shown = sessions.slice(-Math.min(sessions.length, RANGES[range]));
  const bars = meta ? inRange(sampleCandles(code, sampleIv), days, RANGES[range]) : [];
  const sourceToggle = own
    ? <Toggle value={source} onChange={setSource} label={st("sym.source")} options={[["sample", st("sym.src.sample")], ["real", st("sym.src.real")]]} />
    : null;
  const c = tone(row.close, row.ref);

  return (
    <main className="page-wrap flex flex-col gap-3 max-w-[1600px] min-w-0">
      <div className="min-w-0 rounded-xl border border-[#d4d4d4] bg-white p-3 sm:p-4 flex flex-col gap-3 text-[#111]">
        <Link to="/carbon-exchange" className="text-[13px] text-[#444] underline w-fit">← {st("sym.back")}</Link>
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-mono text-[24px] font-bold">{code}</h1>
              {own && <span className="rounded bg-[#111] px-1.5 py-0.5 text-[11px] font-bold text-white">{st("board.own")}</span>}
              <span className="rounded border border-[#111] px-1.5 py-0.5 text-[11px] font-bold">{st(source === "real" ? "xch.simBadge" : "board.sampleBadge")}</span>
            </div>
            <p className="text-[14px] text-[#444]">{lang === "vi" ? meta.vi : meta.en}</p>
          </div>
          {source === "sample" && (
            <div className="text-right">
              <div className="font-mono text-[28px] font-bold leading-none" style={{ color: c }}>{fmtNum(row.close, lang)}</div>
              <div className="font-mono text-[14px]" style={{ color: c }}>
                {row.change > 0 ? "▲" : row.change < 0 ? "▼" : "■"} {signed(row.change, lang)} ({signed(row.change_pct, lang)}%)
              </div>
              <div className="text-[11.5px] text-[#6b6b6b]">{st("sym.closeOf", { date: fmtDay(row.date, lang) })}</div>
            </div>
          )}
        </header>
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_320px] items-start">
          <div className="flex flex-col gap-3 min-w-0">
            {source === "real" ? (
              <RealView lang={lang} st={st} interval={interval} setInterval={setIv} controls={sourceToggle} />
            ) : (
              <>
                <SampleNote />
                <div className="flex flex-wrap gap-x-6 gap-y-2 rounded-lg border border-[#d4d4d4] px-3 py-2" aria-label={st("sym.summary")}>
                  <Stat label={st("board.col.ref")} value={fmtNum(row.ref, lang)} color={REF} />
                  <Stat label={st("board.col.open")} value={fmtNum(row.open, lang)} color={tone(row.open, row.ref)} />
                  <Stat label={st("board.col.close")} value={fmtNum(row.close, lang)} color={c} />
                  <Stat label={st("board.col.high")} value={fmtNum(row.high, lang)} color={tone(row.high, row.ref)} />
                  <Stat label={st("board.col.low")} value={fmtNum(row.low, lang)} color={tone(row.low, row.ref)} />
                  <Stat label={st("board.col.volume")} value={`${fmtNum(row.volume_kg, lang)} kg`} />
                  <Stat label={st("board.col.range3m")} value={`${fmtNum(row.low_3m, lang)} – ${fmtNum(row.high_3m, lang)}`} />
                </div>
                <div className="rounded-lg border border-[#d4d4d4]">
                  <PriceChart candles={bars} interval={sampleIv} max={CHART_MAX} lang={lang} title={st("sym.chart")}
                    controls={<div className="flex flex-wrap gap-2">{sourceToggle}
                      <Toggle value={range} onChange={setRange} label={st("sym.range")} options={Object.keys(RANGES).map((k) => [k, st(`sym.r.${k}`)])} />
                      <Toggle value={sampleIv} onChange={setSampleIv} label={st("sym.interval")} options={INTERVALS[range].map((k) => [k, st(`sym.iv.${k}`)])} /></div>} />
                </div>
                <SessionTable rows={sessionRows(sessions).slice(0, shown.length)} lang={lang} st={st} />
              </>
            )}
          </div>
          <PhoneWallet />
        </div>
      </div>
    </main>
  );
}
