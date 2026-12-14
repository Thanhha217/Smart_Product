// Real figures of the HNX domestic carbon exchange (lib/realMarket.js), with their sources.
// Too few trades are published for a session chart, so the panel lists them as stated.
import { useI18n } from "../../../i18n/LanguageContext";
import { useShopText } from "../../../i18n/shop";
import { ACCESSED, HNX_VN2025 as M, SOURCES } from "../../../lib/realMarket";

const n = (v, lang) => new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US").format(v);
const day = (iso, lang) => new Intl.DateTimeFormat(lang === "vi" ? "vi-VN" : "en-GB", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" }).format(new Date(`${iso}T00:00:00Z`));
const month = (ym) => `${ym.slice(5, 7)}/${ym.slice(0, 4)}`;

export default function RealMarketPanel() {
  const { lang } = useI18n();
  const st = useShopText();
  return (
    <section className="rounded-lg border-2 border-[#111] bg-white p-3 flex flex-col gap-2.5" aria-label={st("real.title")}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-[15px] font-bold text-[#111]">{st("real.title")}</h2>
        <span className="rounded bg-[#111] px-1.5 py-0.5 text-[11px] font-bold text-white">{st("real.badge")}</span>
      </div>
      <p className="text-[13px] text-[#444]">
        {st("real.lead", { code: M.code, opened: day(M.opened, lang), last: day(M.last_trading_day, lang), alloc: n(M.allowances_allocated, lang) })}
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead className="bg-[#111] text-[12px] text-white">
            <tr>
              <th className="px-2 py-1.5 text-left font-semibold">{st("real.col.when")}</th>
              <th className="px-2 py-1.5 text-right font-semibold">{st("real.col.trades")}</th>
              <th className="px-2 py-1.5 text-right font-semibold">{st("real.col.volume")}</th>
              <th className="px-2 py-1.5 text-right font-semibold">{st("real.col.price")}</th>
              <th className="px-2 py-1.5 text-right font-semibold">{st("real.col.value")}</th>
            </tr>
          </thead>
          <tbody>
            {M.trades.map((t) => (
              <tr key={t.when} className="border-t border-[#eee] font-mono">
                <td className="px-2 py-1.5 text-left">{t.day_known ? day(t.when, lang) : `${st("real.month")} ${month(t.when)}`}</td>
                <td className="px-2 py-1.5 text-right">{t.count}</td>
                <td className="px-2 py-1.5 text-right">{n(t.volume_t, lang)}</td>
                <td className="px-2 py-1.5 text-right">{t.price_min === t.price_max ? n(t.price_min, lang) : `${n(t.price_min, lang)} – ${n(t.price_max, lang)}`}</td>
                <td className="px-2 py-1.5 text-right">{t.value_vnd_over ? `> ${n(t.value_vnd_over, lang)}` : st("real.notStated")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-[12.5px] text-[#111]">{st("real.totals", { trades: M.trades_total, t: n(M.volume_total_t, lang), credits: M.credit_codes_listed, asOf: day(M.as_of, lang) })}</p>
      <p className="text-[12px] text-[#6b6b6b]">{st("real.limits")}</p>
      <p className="text-[12px] text-[#6b6b6b]">
        {st("real.sources", { date: day(ACCESSED, lang) })}{" "}
        {Object.values(SOURCES).map((s, i) => (
          <span key={s.url}>{i > 0 && " · "}<a href={s.url} target="_blank" rel="noreferrer noopener" className="underline text-[#111]">{s.name}</a></span>
        ))}
      </p>
    </section>
  );
}
