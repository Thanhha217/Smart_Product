// /carbon-exchange — price board of carbon credit codes (white / black theme, read only: no buy or
// sell button). Every row is SAMPLE data from lib/sampleMarket.js (fixed seed and dates) and the page
// says so; CO2E-SIM is this project's own code, whose real matched trades are on its symbol page.
// Right column: the test-mode phone e-wallet.
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useI18n } from "../i18n/LanguageContext";
import { useShopText } from "../i18n/shop";
import { FIRST_DAY, LAST_DAY, SEED, boardRows, sessionDays } from "../lib/sampleMarket";
import { DOWN, REF, UP } from "./components/exchange/PriceChart";
import PhoneWallet from "./components/exchange/PhoneWallet";
import RealMarketPanel from "./components/exchange/RealMarketPanel";

export const fmtNum = (n, lang, max = 2) =>
  n === null || n === undefined ? "–" : new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US", { maximumFractionDigits: max }).format(n);
export const fmtDay = (iso, lang) =>
  new Intl.DateTimeFormat(lang === "vi" ? "vi-VN" : "en-GB", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" }).format(new Date(`${iso}T00:00:00Z`));

// colour of a price against the reference (previous close), like a stock board
export const tone = (p, ref) => (p > ref ? UP : p < ref ? DOWN : REF);
export const signed = (n, lang, max = 2) => `${n > 0 ? "+" : ""}${fmtNum(n, lang, max)}`;

export function Sparkline({ values, width = 72, height = 24 }) {
  if (!values || values.length < 2) return null;
  const lo = Math.min(...values), hi = Math.max(...values);
  const span = hi - lo || 1;
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * width).toFixed(1)},${(height - 2 - ((v - lo) / span) * (height - 4)).toFixed(1)}`).join(" ");
  const color = values[values.length - 1] >= values[0] ? UP : DOWN;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} aria-hidden="true" className="inline-block">
      <polyline points={pts} fill="none" stroke={color} strokeWidth="1.4" />
    </svg>
  );
}

export function SampleNote({ className = "" }) {
  const st = useShopText();
  const { lang } = useI18n();
  return (
    <p role="note" className={`rounded-md border border-[#111] bg-[#f5f5f5] px-3 py-2 text-[12.5px] font-medium text-[#111] ${className}`}>
      {st("board.sampleNote", { from: fmtDay(FIRST_DAY, lang), to: fmtDay(LAST_DAY, lang), n: sessionDays().length, seed: SEED })}
    </p>
  );
}

export default function CarbonBoard() {
  const { lang } = useI18n();
  const st = useShopText();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const rows = useMemo(() => boardRows(), []);
  const shown = rows.filter((r) => {
    const k = q.trim().toLowerCase();
    return !k || r.code.toLowerCase().includes(k) || r[lang === "vi" ? "vi" : "en"].toLowerCase().includes(k);
  });
  const up = rows.filter((r) => r.change > 0).length;
  const down = rows.filter((r) => r.change < 0).length;
  const th = "px-1.5 py-2 text-right font-semibold whitespace-nowrap";
  const td = "px-1.5 py-1.5 text-right font-mono whitespace-nowrap";

  return (
    <main className="page-wrap flex flex-col gap-3 max-w-[1600px] min-w-0">
      <div className="min-w-0 rounded-xl border border-[#d4d4d4] bg-white p-3 sm:p-4 flex flex-col gap-3 text-[#111]">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-[22px] font-bold">{st("board.title")}</h1>
            <p className="text-[13.5px] text-[#444] max-w-3xl">{st("board.lead")}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[13px]" aria-label={st("board.breadth")}>
            <span className="rounded-md border border-[#d4d4d4] px-2.5 py-1" style={{ color: UP }}>▲ {st("board.up", { n: up })}</span>
            <span className="rounded-md border border-[#d4d4d4] px-2.5 py-1" style={{ color: DOWN }}>▼ {st("board.down", { n: down })}</span>
            <span className="rounded-md border border-[#d4d4d4] px-2.5 py-1" style={{ color: REF }}>■ {st("board.flat", { n: rows.length - up - down })}</span>
          </div>
        </header>
        <SampleNote />
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_320px] items-start">
          <section className="min-w-0 rounded-lg border border-[#d4d4d4]" aria-label={st("board.table")}>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e5e5e5] px-3 py-2">
              <h2 className="text-[14px] font-semibold">{st("board.session", { date: fmtDay(rows[0].date, lang) })}</h2>
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={st("board.search")} aria-label={st("board.search")}
                className="w-48 rounded-md border border-[#bdbdbd] bg-white px-2.5 py-1 text-[13px] text-[#111] outline-none focus:border-[#111]" />
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead className="bg-[#111] text-white text-[12px]">
                  <tr>
                    <th className="px-2 py-2 text-left font-semibold">{st("board.col.code")}</th>
                    <th className={th}>{st("board.col.ref")}</th>
                    <th className={th}>{st("board.col.open")}</th>
                    <th className={th}>{st("board.col.high")}</th>
                    <th className={th}>{st("board.col.low")}</th>
                    <th className={th}>{st("board.col.close")}</th>
                    <th className={th}>+/-</th>
                    <th className={th}>%</th>
                    <th className={th}>{st("board.col.volume")}</th>
                    <th className="px-2 py-2 text-center font-semibold">{st("board.col.trend")}</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.code} onClick={() => navigate(`/carbon-exchange/${encodeURIComponent(r.code)}`)}
                      className={`cursor-pointer border-t border-[#eee] hover:bg-[#f5f5f5] ${r.own ? "bg-[#fafafa]" : ""}`}>
                      <td className="px-2 py-1.5 text-left">
                        <Link to={`/carbon-exchange/${encodeURIComponent(r.code)}`} className="font-mono font-bold underline-offset-2 hover:underline" style={{ color: tone(r.close, r.ref) }}
                          onClick={(e) => e.stopPropagation()}>{r.code}</Link>
                        {r.own && <span className="ml-1.5 rounded bg-[#111] px-1 py-px text-[10.5px] font-bold text-white align-middle">{st("board.own")}</span>}
                        <div className="text-[11.5px] text-[#6b6b6b] max-w-[170px] truncate">{lang === "vi" ? r.vi : r.en}</div>
                      </td>
                      <td className={td} style={{ color: REF }}>{fmtNum(r.ref, lang)}</td>
                      <td className={td} style={{ color: tone(r.open, r.ref) }}>{fmtNum(r.open, lang)}</td>
                      <td className={td} style={{ color: tone(r.high, r.ref) }}>{fmtNum(r.high, lang)}</td>
                      <td className={td} style={{ color: tone(r.low, r.ref) }}>{fmtNum(r.low, lang)}</td>
                      <td className={`${td} font-bold`} style={{ color: tone(r.close, r.ref) }}>{fmtNum(r.close, lang)}</td>
                      <td className={td} style={{ color: tone(r.close, r.ref) }}>{signed(r.change, lang)}</td>
                      <td className={td} style={{ color: tone(r.close, r.ref) }}>{r.change > 0 ? "▲" : r.change < 0 ? "▼" : "■"} {signed(r.change_pct, lang)}%</td>
                      <td className={td}>{fmtNum(r.volume_kg, lang)}</td>
                      <td className="px-2 py-1.5 text-center"><Sparkline values={r.closes} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {shown.length === 0 && <p className="p-3 text-[13px] text-[#6b6b6b]">{st("board.none")}</p>}
            </div>
            <p className="border-t border-[#e5e5e5] px-3 py-2 text-[12px] text-[#6b6b6b]">{st("board.legend")}</p>
          </section>
          <div className="flex flex-col gap-3">
            <PhoneWallet />
          </div>
        </div>
        <RealMarketPanel />
      </div>
    </main>
  );
}
